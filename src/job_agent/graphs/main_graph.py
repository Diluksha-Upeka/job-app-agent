r"""Assembly of the multi-agent graph.

Topology
--------
    START -> intake
    intake -+-> jd_parser ------+-> scoring_gate      (parallel fan-out / fan-in)
            +-> resume_parser --+
            \-> finalize                              (input validation failed)

    scoring_gate =Send()=> score_requirement xN -> fit_scorer   (map / reduce)
    fit_scorer -> supervisor

    supervisor -Command(goto)-> scoring_gate | advisor | resume_tailor
                              | human_review | finalize
    advisor       -> supervisor
    resume_tailor -> supervisor      (subgraph)
    human_review -+-> cover_letter_writer  (interrupt() suspends here)
                  \-> finalize             (human declined)

    cover_letter_writer -> critic -+-> cover_letter_writer   (reflection cycle)
                                   \-> finalize
    finalize -> END

Every LLM-calling node carries a `RetryPolicy`. Retrying on `ValidationError`
is the one that earns its keep: with structured output, a malformed generation
surfaces as a validation failure, and one retry usually fixes it.
"""

from __future__ import annotations

from typing import Literal

import httpx
from langgraph.graph import END, START, StateGraph
from langgraph.types import CachePolicy, RetryPolicy
from pydantic import ValidationError

from job_agent.agents import (
    aggregate_fit,
    analyze_gaps,
    critique_letter,
    dispatch_scorers,
    finalize,
    intake,
    parse_job_description,
    parse_resume,
    request_human_direction,
    score_requirement,
    should_revise,
    supervise,
    tailor_resume,
    write_cover_letter,
)
from job_agent.config import get_settings
from job_agent.observability import get_logger
from job_agent.state import JobAppState

log = get_logger(__name__)


_RETRYABLE: tuple[type[Exception], ...] = (
    ValidationError,
    httpx.HTTPError,
    httpx.TimeoutException,
    ConnectionError,
    TimeoutError,
)


def _should_retry(exc: Exception) -> bool:
    """Retry transient failures and bad generations, nothing else.

    Deliberately narrow: retrying a programming error just burns three times
    the tokens before failing with the same traceback.

    The `tool_use_failed` case is the one worth calling out. Groq validates
    tool-call arguments against the JSON schema server-side and returns a 400
    when the model's output does not conform. That is a *generation* failure,
    not a bad request -- the identical call usually succeeds on retry -- so it
    is retried, while every other 400 is treated as a real client error and
    fails fast.
    """
    if isinstance(exc, _RETRYABLE):
        return True

    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status == 429 or (status is not None and 500 <= status < 600):
        return True

    if status == 400:
        body = str(getattr(exc, "body", "") or exc)
        return "tool_use_failed" in body or "did not match schema" in body

    return False


def _llm_retry() -> RetryPolicy:
    return RetryPolicy(
        max_attempts=get_settings().node_max_attempts,
        initial_interval=0.5,
        backoff_factor=2.0,
        jitter=True,
        retry_on=_should_retry,
    )


def route_after_intake(
    state: JobAppState,
) -> list[Literal["jd_parser", "resume_parser"]] | Literal["finalize"]:
    """Fan out to both parsers, or bail out if intake rejected the input.

    Returning a *list* of node names is what triggers parallel execution: both
    parsers run in the same superstep, so the two multi-second LLM calls
    overlap instead of queueing.
    """
    if state.get("status") == "failed":
        return "finalize"
    return ["jd_parser", "resume_parser"]


def route_after_human(
    state: JobAppState,
) -> Literal["cover_letter_writer", "finalize"]:
    """Respect the human's decision after the review interrupt."""
    direction = state.get("human_direction")
    if direction is not None and not direction.approved:
        log.info("human declined; skipping generation")
        return "finalize"
    return "cover_letter_writer"


def scoring_gate(state: JobAppState) -> dict:
    """Fan-in barrier between parsing and scoring.

    Both parser branches converge here, so LangGraph runs it after both have
    completed. It also counts scoring waves: a posting with more requirements
    than `max_concurrent_scorers` is scored in several passes, and the counter
    is what bounds that loop.
    """
    return {
        "visited": ["scoring_gate"],
        "scoring_waves": int(state.get("scoring_waves", 0)) + 1,
    }


def dispatch_or_skip(state: JobAppState):
    """Launch the map workers, or skip straight to the reduce step.

    `dispatch_scorers` returns an empty list when every requirement already
    has an assessment (which happens when the supervisor loops back here).
    An empty conditional edge is a dead end, so fall through to `fit_scorer`.
    """
    sends = dispatch_scorers(state)
    return sends if sends else ["fit_scorer"]


def build_graph(
    *,
    checkpointer=None,
    store=None,
    cache=None,
):
    """Wire and compile the graph.

    A checkpointer is required for `interrupt()` to work; `runtime.get_graph()`
    supplies one. Passing `None` yields a graph that runs end-to-end without
    human review, which is what the test suite uses.
    """
    builder = StateGraph(JobAppState)
    retry = _llm_retry()

    # --- Intake ---------------------------------------------------------------
    builder.add_node("intake", intake, retry_policy=retry)

    # --- Parallel parsing fan-out --------------------------------------------
    # The JD parse is cached: re-running the same posting (a retry, or a second
    # candidate against the same job) reuses the parse instead of paying again.
    builder.add_node(
        "jd_parser",
        parse_job_description,
        retry_policy=retry,
        cache_policy=CachePolicy(ttl=3600),
    )
    builder.add_node("resume_parser", parse_resume, retry_policy=retry)

    # --- Map / reduce ---------------------------------------------------------
    builder.add_node("scoring_gate", scoring_gate)
    builder.add_node(
        "score_requirement",
        score_requirement,
        retry_policy=retry,  # workers receive ScorerTask payloads, not full state
    )
    # `defer=True` holds the reduce step until every map worker has landed,
    # even if the branches finish in different supersteps.
    builder.add_node("fit_scorer", aggregate_fit, defer=True)

    # --- Orchestration --------------------------------------------------------
    # `destinations` is metadata only -- it does not constrain the Command,
    # but it lets LangGraph render the dynamic edges in a diagram.
    builder.add_node(
        "supervisor",
        supervise,
        retry_policy=retry,
        destinations=(
            "scoring_gate",
            "advisor",
            "resume_tailor",
            "human_review",
            "finalize",
        ),
    )

    # --- Branches -------------------------------------------------------------
    builder.add_node("advisor", analyze_gaps, retry_policy=retry)
    builder.add_node("resume_tailor", tailor_resume, retry_policy=retry)
    builder.add_node("human_review", request_human_direction)
    builder.add_node("cover_letter_writer", write_cover_letter, retry_policy=retry)
    builder.add_node("critic", critique_letter, retry_policy=retry)
    builder.add_node("finalize", finalize)

    # --- Edges ----------------------------------------------------------------
    builder.add_edge(START, "intake")
    builder.add_conditional_edges(
        "intake", route_after_intake, ["jd_parser", "resume_parser", "finalize"]
    )

    # Both parsers converge on the gate: this is the fan-in.
    builder.add_edge("jd_parser", "scoring_gate")
    builder.add_edge("resume_parser", "scoring_gate")

    builder.add_conditional_edges(
        "scoring_gate", dispatch_or_skip, ["score_requirement", "fit_scorer"]
    )
    builder.add_edge("score_requirement", "fit_scorer")
    builder.add_edge("fit_scorer", "supervisor")

    # Worker branches report back to the supervisor, which decides what's next.
    builder.add_edge("advisor", "supervisor")
    builder.add_edge("resume_tailor", "supervisor")

    # The HITL gate honours a rejection: an unconditional edge here would
    # write a letter for a user who just said no.
    builder.add_conditional_edges(
        "human_review", route_after_human, ["cover_letter_writer", "finalize"]
    )

    # The reflection cycle.
    builder.add_edge("cover_letter_writer", "critic")
    builder.add_conditional_edges(
        "critic", should_revise, ["cover_letter_writer", "finalize"]
    )

    builder.add_edge("finalize", END)

    compiled = builder.compile(
        checkpointer=checkpointer,
        store=store,
        cache=cache,
        name="job_application_agent",
    )
    log.info("graph compiled nodes=%d", len(builder.nodes))
    return compiled
