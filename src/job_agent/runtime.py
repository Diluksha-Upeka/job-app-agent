"""Runtime wiring: checkpointer, store, cache and the compiled graph.

Separated from `build_graph` so that the graph's topology stays independent of
where its state is persisted. Tests compile with no checkpointer, the CLI and
Streamlit use SQLite, and swapping in Postgres for a multi-replica deployment
is a change to this file alone.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from langgraph.cache.memory import InMemoryCache
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

from job_agent.config import get_settings
from job_agent.observability import get_logger, new_run_id
from job_agent.serde import build_serializer
from job_agent.state import initial_state

log = get_logger(__name__)

_lock = threading.Lock()
_graph = None
_resources: dict[str, Any] = {}


def build_checkpointer() -> BaseCheckpointSaver:
    """Durable run state.

    SQLite is the right default for a single-process deployment: it survives
    restarts, which is what makes a mid-run `interrupt()` resumable from a
    fresh process. `check_same_thread=False` is required because Streamlit and
    FastAPI both serve requests from a worker pool.
    """
    settings = get_settings()
    if settings.checkpoint_backend == "memory":
        log.info("checkpointer: in-memory (state is lost on restart)")
        return InMemorySaver(serde=build_serializer())

    conn = sqlite3.connect(
        str(settings.checkpoint_path), check_same_thread=False, timeout=30.0
    )
    conn.execute("PRAGMA journal_mode=WAL")  # concurrent readers during a write
    saver = SqliteSaver(conn, serde=build_serializer())
    saver.setup()
    _resources["checkpoint_conn"] = conn
    log.info("checkpointer: sqlite at %s", settings.checkpoint_path)
    return saver


def build_store() -> BaseStore:
    """Cross-thread long-term memory (cached candidate profiles, history).

    InMemoryStore is used here because the SQLite store backend is not part of
    the pinned dependency set; for multi-replica deployments swap in
    `AsyncPostgresStore`. The call sites in `memory.py` are backend-agnostic.
    """
    return InMemoryStore()


def get_graph(*, force_rebuild: bool = False):
    """Process-wide compiled graph singleton (thread-safe)."""
    global _graph
    with _lock:
        if _graph is None or force_rebuild:
            _graph = _build()
        return _graph


def _build():
    from job_agent.graphs.main_graph import build_graph

    return build_graph(
        checkpointer=build_checkpointer(),
        store=build_store(),
        cache=InMemoryCache(),
    )


def make_config(
    thread_id: str,
    *,
    user_id: str = "anonymous",
    recursion_limit: int = 40,
) -> dict[str, Any]:
    """Build the per-run config.

    `thread_id` is the unit of persistence: reuse it to resume an interrupted
    run, change it to start a fresh one. `recursion_limit` is a hard stop on
    total supersteps -- cheap insurance against a routing bug looping the
    supervisor forever.
    """
    return {
        "configurable": {"thread_id": thread_id, "user_id": user_id},
        "recursion_limit": recursion_limit,
    }


def new_thread_id() -> str:
    return f"thread-{new_run_id()}"


def start_state(job_input: str, resume_text: str) -> dict[str, Any]:
    return dict(initial_state(job_input, resume_text, new_run_id()))


@contextmanager
def ephemeral_graph() -> Iterator[Any]:
    """A throwaway graph with in-memory persistence, for tests and scripts."""
    from job_agent.graphs.main_graph import build_graph

    graph = build_graph(
        checkpointer=InMemorySaver(serde=build_serializer()),
        store=InMemoryStore(),
        cache=InMemoryCache(),
    )
    try:
        yield graph
    finally:
        pass


def shutdown() -> None:
    """Close resources held by the singleton. Called by the API's lifespan."""
    global _graph
    with _lock:
        conn = _resources.pop("checkpoint_conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception as exc:
                log.warning("closing checkpoint connection failed: %s", exc)
        _graph = None
