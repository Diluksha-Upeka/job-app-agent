"""Custom progress events pushed out of the graph while it runs.

`get_stream_writer()` gives any node a handle to LangGraph's `custom` stream
channel. The FastAPI layer forwards these as SSE and Streamlit renders them,
so the user sees "scoring 11 requirements" rather than a frozen spinner.
Falls back to a no-op outside a graph context, which keeps nodes unit-testable.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from langgraph.config import get_stream_writer

from job_agent.observability import get_logger, log_kv

log = get_logger(__name__)

Phase = Literal[
    "intake",
    "parsing",
    "scoring",
    "aggregating",
    "routing",
    "advising",
    "tailoring",
    "writing",
    "critiquing",
    "awaiting_human",
    "finalizing",
]


def emit(phase: Phase, message: str, **data: Any) -> None:
    """Push one progress event to the `custom` stream channel."""
    event = {"phase": phase, "message": message, **data}
    try:
        writer = get_stream_writer()
    except Exception:
        writer = None
    if writer is not None:
        writer(event)
    log_kv(log, logging.INFO, message, phase=phase, **data)
