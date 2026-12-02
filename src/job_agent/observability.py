"""Structured logging and tracing setup.

Every agent node logs through `get_logger(__name__)`. In `json` mode the
output is one JSON object per line, which is what a log shipper
(Loki / CloudWatch / Datadog) expects; `console` mode stays readable locally.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from job_agent.config import get_settings

try:  # pragma: no cover - import shape varies across langgraph versions
    from langgraph.errors import GraphBubbleUp as _GraphBubbleUp

    _CONTROL_FLOW: tuple[type[BaseException], ...] = (_GraphBubbleUp,)
except ImportError:  # pragma: no cover
    from langgraph.errors import GraphInterrupt as _GraphInterrupt

    _CONTROL_FLOW = (_GraphInterrupt,)

# Correlates every log line emitted during one graph run.
run_id_var: ContextVar[str] = ContextVar("run_id", default="-")
node_var: ContextVar[str] = ContextVar("node", default="-")

_CONFIGURED = False


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "run_id": run_id_var.get(),
            "node": node_var.get(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        extra = getattr(record, "extra_fields", None)
        if extra:
            payload.update(extra)
        return json.dumps(payload, default=str)


class _ConsoleFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        node = node_var.get()
        prefix = f"[{node}] " if node != "-" else ""
        base = f"{self.formatTime(record, '%H:%M:%S')} {record.levelname:<7} {prefix}{record.getMessage()}"
        extra = getattr(record, "extra_fields", None)
        if extra:
            base += "  " + " ".join(f"{k}={v}" for k, v in extra.items())
        if record.exc_info:
            base += "\n" + self.formatException(record.exc_info)
        return base


def configure_logging() -> None:
    """Idempotently install the root log handler and wire up LangSmith."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    settings = get_settings()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        _JsonFormatter() if settings.log_format == "json" else _ConsoleFormatter()
    )

    root = logging.getLogger("job_agent")
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(settings.log_level)
    root.propagate = False

    # Third-party noise that drowns out our own lines during fan-out.
    for noisy in ("httpx", "httpcore", "urllib3", "groq"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if settings.langsmith_tracing:
        # LangGraph/LangChain read these at call time, so setting them here is
        # enough to trace the whole graph with zero per-node code.
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(f"job_agent.{name.removeprefix('job_agent.')}")


def log_kv(logger: logging.Logger, level: int, msg: str, **fields: Any) -> None:
    """Log `msg` with structured key/value fields attached."""
    logger.log(level, msg, extra={"extra_fields": fields})


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]


@contextmanager
def node_span(name: str, logger: logging.Logger | None = None) -> Iterator[None]:
    """Tag logs with the active node name and emit a duration on exit.

    Used by every agent node so that a slow or failing step is attributable
    without threading a tracer through the state.
    """
    log = logger or get_logger("span")
    token = node_var.set(name)
    started = time.perf_counter()
    try:
        yield
    except _CONTROL_FLOW as exc:
        # GraphInterrupt/GraphBubbleUp are how LangGraph suspends a run for
        # human review. Logging them as errors would make every HITL pause
        # look like an incident.
        log_kv(
            log,
            logging.DEBUG,
            "node suspended",
            node=name,
            reason=type(exc).__name__,
        )
        raise
    except Exception as exc:
        log_kv(
            log,
            logging.ERROR,
            "node failed",
            node=name,
            elapsed_ms=round((time.perf_counter() - started) * 1000, 1),
            error=type(exc).__name__,
        )
        raise
    else:
        log_kv(
            log,
            logging.INFO,
            "node ok",
            elapsed_ms=round((time.perf_counter() - started) * 1000, 1),
        )
    finally:
        node_var.reset(token)
