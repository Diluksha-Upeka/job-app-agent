"""HTTP surface for the agent graph.

Design notes
------------
* **Streaming over polling.** `POST /runs` returns Server-Sent Events, mixing
  LangGraph's `custom` progress channel with `updates` from each node, so a
  client renders progress as it happens. A 40-second request that reports
  nothing until it finishes is the wrong shape for an agent pipeline.
* **Interrupts are a first-class response.** When the graph suspends for human
  review the stream emits an `interrupt` event and ends cleanly. The client
  answers on `POST /runs/{thread_id}/resume`, which streams the remainder.
* **Async all the way down.** The API builds its own graph with
  `AsyncSqliteSaver`, so a suspended run survives a process restart and
  concurrent requests don't block on each other's LLM calls.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from langgraph.cache.memory import InMemoryCache
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command
from sse_starlette.sse import EventSourceResponse

from api.models import (
    AnalyzeRequest,
    HealthResponse,
    ResumeRequest,
    RunSummary,
)
from job_agent import __version__
from job_agent.config import get_settings
from job_agent.graphs import build_graph
from job_agent.observability import configure_logging, get_logger, new_run_id
from job_agent.serde import build_serializer
from job_agent.state import initial_state

log = get_logger(__name__)

_state: dict[str, Any] = {}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    settings = get_settings()

    # `from_conn_string` is an async context manager; hold it open for the
    # process lifetime so suspended runs stay resumable.
    saver_cm = AsyncSqliteSaver.from_conn_string(str(settings.checkpoint_path))
    saver = await saver_cm.__aenter__()
    saver.serde = build_serializer()
    await saver.setup()

    _state["saver_cm"] = saver_cm
    _state["graph"] = build_graph(
        checkpointer=saver, store=InMemoryStore(), cache=InMemoryCache()
    )
    log.info("api ready version=%s checkpoints=%s", __version__, settings.checkpoint_path)
    try:
        yield
    finally:
        await saver_cm.__aexit__(None, None, None)
        _state.clear()
        log.info("api shut down")


app = FastAPI(
    title="Job Application Agent",
    version=__version__,
    description="Multi-agent job application analysis built on LangGraph + Groq.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten to your front-end origin before deploying
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def _graph():
    graph = _state.get("graph")
    if graph is None:  # pragma: no cover - lifespan guarantees this
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "graph not ready")
    return graph


def _config(thread_id: str, user_id: str) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": thread_id, "user_id": user_id},
        "recursion_limit": 40,
    }


def _thread_exists(snapshot: Any) -> bool:
    """Whether a checkpoint was ever written for this thread.

    `snapshot.config` is not a usable signal: it echoes whatever config was
    passed in, so an unknown thread yields a truthy config with empty values.
    `created_at` is only set once a checkpoint exists.
    """
    return snapshot.created_at is not None


def _sse(event: str, data: Any) -> dict[str, str]:
    return {"event": event, "data": json.dumps(data, default=str)}


def _summarise(thread_id: str, values: dict[str, Any], interrupt: Any = None) -> RunSummary:
    """Project graph state onto the API's response model."""
    return RunSummary(
        thread_id=thread_id,
        run_id=values.get("run_id"),
        status="awaiting_human" if interrupt is not None else values.get("status", "running"),
        awaiting_human=interrupt is not None,
        interrupt=interrupt,
        job_spec=values.get("job_spec"),
        candidate=values.get("candidate"),
        fit_report=values.get("fit_report"),
        gap_analysis=values.get("gap_analysis"),
        tailored_resume=values.get("tailored_resume"),
        cover_letter=values.get("cover_letter"),
        critique=values.get("critique"),
        revision_count=int(values.get("revision_count", 0)),
        trace=list(values.get("trace", [])),
        errors=list(values.get("errors", [])),
    )


async def _run_stream(
    graph: Any,
    payload: Any,
    config: dict[str, Any],
    thread_id: str,
    request: Request,
) -> AsyncIterator[dict[str, str]]:
    """Translate LangGraph's multi-mode stream into SSE events."""
    yield _sse("start", {"thread_id": thread_id})
    try:
        async for mode, chunk in graph.astream(
            payload, config, stream_mode=["custom", "updates"]
        ):
            if await request.is_disconnected():
                # The run is checkpointed, so an abandoned HTTP connection
                # does not lose work -- the client can reconnect and resume.
                log.info("client disconnected thread=%s", thread_id)
                return

            if mode == "custom":
                yield _sse("progress", chunk)
            elif mode == "updates":
                if "__interrupt__" in chunk:
                    interrupts = chunk["__interrupt__"]
                    value = interrupts[0].value if interrupts else None
                    yield _sse("interrupt", {"thread_id": thread_id, "request": value})
                    return
                for node in chunk:
                    yield _sse("node", {"node": node})
    except asyncio.CancelledError:  # pragma: no cover
        raise
    except Exception as exc:
        log.exception("run failed thread=%s", thread_id)
        yield _sse("error", {"error": f"{type(exc).__name__}: {exc}"})
        return

    snapshot = await graph.aget_state(config)
    yield _sse("result", _summarise(thread_id, snapshot.values).model_dump(mode="json"))
    yield _sse("end", {"thread_id": thread_id})


@app.get("/healthz", response_model=HealthResponse)
async def healthz() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        version=__version__,
        models={
            "heavy": settings.model_heavy,
            "fast": settings.model_fast,
            "fallback": settings.model_fallback,
        },
        checkpoint_backend=settings.checkpoint_backend,
    )


@app.get("/graph")
async def graph_topology() -> dict[str, str]:
    """The compiled topology as Mermaid, for docs and debugging."""
    return {"mermaid": _graph().get_graph().draw_mermaid()}


@app.post("/runs")
async def start_run(body: AnalyzeRequest, request: Request) -> EventSourceResponse:
    """Start a run and stream progress as SSE."""
    graph = _graph()
    thread_id = body.thread_id or f"thread-{new_run_id()}"
    config = _config(thread_id, body.user_id)
    payload = dict(initial_state(body.job_input, body.resume_text, new_run_id()))
    return EventSourceResponse(
        _run_stream(graph, payload, config, thread_id, request)
    )


@app.post("/runs/{thread_id}/resume")
async def resume_run(
    thread_id: str, body: ResumeRequest, request: Request
) -> EventSourceResponse:
    """Answer a `pre_write_direction` interrupt and stream the rest of the run."""
    graph = _graph()
    config = _config(thread_id, "anonymous")

    snapshot = await graph.aget_state(config)
    if not _thread_exists(snapshot):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown thread '{thread_id}'")
    if not snapshot.next:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"thread '{thread_id}' is not awaiting input"
        )

    config = _config(thread_id, body.user_id)
    return EventSourceResponse(
        _run_stream(
            graph,
            Command(resume=body.model_dump(exclude={"user_id"})),
            config,
            thread_id,
            request,
        )
    )


@app.get("/runs/{thread_id}", response_model=RunSummary)
async def get_run(thread_id: str) -> RunSummary:
    """Current state of a run, including any pending interrupt."""
    graph = _graph()
    snapshot = await graph.aget_state(_config(thread_id, "anonymous"))
    if not _thread_exists(snapshot):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown thread '{thread_id}'")

    interrupt = None
    for task in snapshot.tasks:
        if task.interrupts:
            interrupt = task.interrupts[0].value
            break
    return _summarise(thread_id, snapshot.values, interrupt)


@app.get("/runs/{thread_id}/history")
async def get_history(thread_id: str, limit: int = 20) -> dict[str, Any]:
    """Superstep-by-superstep history -- the audit trail for one run."""
    graph = _graph()
    steps: list[dict[str, Any]] = []
    async for snapshot in graph.aget_state_history(
        _config(thread_id, "anonymous"), limit=max(1, min(limit, 100))
    ):
        steps.append(
            {
                "step": snapshot.metadata.get("step") if snapshot.metadata else None,
                "source": snapshot.metadata.get("source") if snapshot.metadata else None,
                "next": list(snapshot.next),
                "status": snapshot.values.get("status"),
            }
        )
    if not steps:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown thread '{thread_id}'")
    return {"thread_id": thread_id, "steps": steps}


@app.exception_handler(ValueError)
async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})
