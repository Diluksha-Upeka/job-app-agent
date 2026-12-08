"""HTTP surface tests, exercised through the real ASGI app.

The graph is the real one; only the model is faked. SSE streams are parsed
back into events so the contract the front end depends on is actually pinned.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from api import main as api_main
from langgraph.cache.memory import InMemoryCache
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from job_agent.graphs import build_graph
from job_agent.schemas import NextStep
from job_agent.serde import build_serializer

pytestmark = pytest.mark.asyncio


@pytest.fixture
def api_app(fake_llm, monkeypatch):
    """Mount the app with in-memory persistence and no real lifespan."""
    graph = build_graph(
        checkpointer=InMemorySaver(serde=build_serializer()),
        store=InMemoryStore(),
        cache=InMemoryCache(),
    )
    monkeypatch.setitem(api_main._state, "graph", graph)
    return api_main.app


@pytest.fixture
async def client(api_app):
    transport = httpx.ASGITransport(app=api_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _parse_sse(text: str) -> list[tuple[str, Any]]:
    """Turn a raw SSE body into (event, payload) pairs."""
    events: list[tuple[str, Any]] = []
    name: str | None = None
    for line in text.splitlines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            raw = line.split(":", 1)[1].strip()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = raw
            events.append((name or "message", payload))
            name = None
    return events


async def _stream(client, url, body) -> list[tuple[str, Any]]:
    async with client.stream("POST", url, json=body) as response:
        assert response.status_code == 200, await response.aread()
        body_text = "".join([chunk async for chunk in response.aiter_text()])
    return _parse_sse(body_text)


PAYLOAD_KEY = "job_input"


@pytest.fixture
def body(job_text, resume_text):
    return {"job_input": job_text, "resume_text": resume_text, "user_id": "u-api"}


# --------------------------------------------------------------------------- #
# Basics
# --------------------------------------------------------------------------- #
async def test_healthz_reports_model_tiers(client):
    response = await client.get("/healthz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert set(payload["models"]) == {"heavy", "fast", "fallback"}


async def test_graph_endpoint_returns_mermaid(client):
    response = await client.get("/graph")
    assert response.status_code == 200
    mermaid = response.json()["mermaid"]
    assert "supervisor" in mermaid
    assert "score_requirement" in mermaid


async def test_short_resume_is_rejected_by_validation(client, job_text):
    response = await client.post(
        "/runs", json={"job_input": job_text, "resume_text": "too short"}
    )
    assert response.status_code == 422


async def test_unknown_thread_is_404(client):
    assert (await client.get("/runs/does-not-exist")).status_code == 404
    assert (
        await client.post("/runs/does-not-exist/resume", json={"approved": True})
    ).status_code == 404


# --------------------------------------------------------------------------- #
# Streaming contract
# --------------------------------------------------------------------------- #
async def test_run_streams_progress_then_a_result(client, body, fake_llm, batch_mode):
    """With human review disabled the run goes end to end in one request."""
    fake_llm.routing_override = NextStep.ADVISE
    events = await _stream(client, "/runs", body)
    names = [name for name, _ in events]

    assert names[0] == "start"
    assert "progress" in names
    assert names[-1] == "end"

    progress = [p for n, p in events if n == "progress"]
    assert {"intake", "parsing", "scoring", "aggregating"} <= {p["phase"] for p in progress}

    result = next(p for n, p in events if n == "result")
    assert result["fit_report"]["fit_score"] > 0
    assert result["gap_analysis"]["remedies"]


async def test_run_emits_an_interrupt_event_and_stops(client, body, fake_llm):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    events = await _stream(client, "/runs", body)
    names = [name for name, _ in events]

    assert "interrupt" in names
    assert "result" not in names, "the run must not report a result while suspended"

    payload = next(p for n, p in events if n == "interrupt")
    assert payload["request"]["kind"] == "pre_write_direction"
    assert payload["request"]["fit_report"]["fit_score"] > 0


# --------------------------------------------------------------------------- #
# Human-in-the-loop over HTTP
# --------------------------------------------------------------------------- #
async def test_resume_completes_the_run(client, body, fake_llm):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    first = await _stream(client, "/runs", body)
    thread_id = next(p for n, p in first if n == "start")["thread_id"]

    second = await _stream(
        client,
        f"/runs/{thread_id}/resume",
        {"approved": True, "tone": "direct", "emphasise": ["PyTorch"]},
    )
    result = next(p for n, p in second if n == "result")
    assert result["status"] == "complete"
    assert result["cover_letter"]
    assert result["critique"]["approved"]


async def test_resuming_a_finished_run_is_a_conflict(client, body, fake_llm):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    first = await _stream(client, "/runs", body)
    thread_id = next(p for n, p in first if n == "start")["thread_id"]
    await _stream(client, f"/runs/{thread_id}/resume", {"approved": True})

    response = await client.post(f"/runs/{thread_id}/resume", json={"approved": True})
    assert response.status_code == 409


async def test_rejection_over_http_produces_no_letter(client, body, fake_llm):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    first = await _stream(client, "/runs", body)
    thread_id = next(p for n, p in first if n == "start")["thread_id"]

    second = await _stream(client, f"/runs/{thread_id}/resume", {"approved": False})
    result = next(p for n, p in second if n == "result")
    assert not result["cover_letter"]


# --------------------------------------------------------------------------- #
# Inspection endpoints
# --------------------------------------------------------------------------- #
async def test_get_run_exposes_the_pending_interrupt(client, body, fake_llm):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    first = await _stream(client, "/runs", body)
    thread_id = next(p for n, p in first if n == "start")["thread_id"]

    payload = (await client.get(f"/runs/{thread_id}")).json()
    assert payload["awaiting_human"] is True
    assert payload["status"] == "awaiting_human"
    assert payload["interrupt"]["kind"] == "pre_write_direction"


async def test_history_is_an_audit_trail(client, body, fake_llm, batch_mode):
    fake_llm.routing_override = NextStep.ADVISE
    first = await _stream(client, "/runs", body)
    thread_id = next(p for n, p in first if n == "start")["thread_id"]

    payload = (await client.get(f"/runs/{thread_id}/history")).json()
    assert len(payload["steps"]) > 5
    assert all("step" in s for s in payload["steps"])


async def test_resuming_an_existing_thread_id_is_supported(client, body, fake_llm, batch_mode):
    fake_llm.routing_override = NextStep.ADVISE
    body = {**body, "thread_id": "fixed-thread-1"}
    events = await _stream(client, "/runs", body)
    assert next(p for n, p in events if n == "start")["thread_id"] == "fixed-thread-1"
    assert (await client.get("/runs/fixed-thread-1")).status_code == 200
