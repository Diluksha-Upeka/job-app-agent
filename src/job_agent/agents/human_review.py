"""Human-in-the-loop checkpoint before any application material is written.

`interrupt()` suspends the graph mid-superstep and persists the whole run to
the checkpointer. The process can exit entirely; a later call with
`Command(resume=...)` and the same `thread_id` picks up exactly here. That is
why this feature is inseparable from checkpointing -- without a checkpointer
`interrupt()` raises.

Placing the gate *here* is deliberate: the human sees a computed fit score and
the real blocking gaps, which is the point at which their input is worth
asking for. Interrupting before analysis would just be a form the user has to
fill in blind.
"""

from __future__ import annotations

from langgraph.types import interrupt

from job_agent.config import get_settings
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.schemas import FitReport, HumanDirection, HumanReviewRequest, Verdict
from job_agent.state import JobAppState

log = get_logger(__name__)

NODE = "human_review"


def request_human_direction(state: JobAppState) -> dict:
    settings = get_settings()
    report: FitReport | None = state.get("fit_report")
    spec = state.get("job_spec")

    # Already answered (e.g. the supervisor looped back here) -- don't
    # re-interrupt and pester the user twice in one run.
    if state.get("human_direction") is not None:
        return {"awaiting_human": False, "visited": [NODE]}

    if not settings.enable_human_review:
        # Batch mode: synthesise a sensible default and carry on.
        return {
            "human_direction": HumanDirection(
                approved=True,
                tone="professional",
                emphasise=report.matched[:3] if report else [],
            ),
            "awaiting_human": False,
            "trace": [f"{NODE}: skipped (human review disabled)"],
            "visited": [NODE],
        }

    with node_span(NODE, log):
        emit("awaiting_human", "Waiting for your direction before drafting...")

        payload = HumanReviewRequest(
            fit_report=report
            or FitReport(
                fit_score=0,
                must_have_coverage=0,
                nice_to_have_coverage=0,
                verdict=Verdict.SKIP,
            ),
            job_title=spec.title if spec else "the role",
            company=spec.company if spec else "the company",
            blocking_gaps=report.blocking_gaps if report else [],
        )

        # Execution stops here. The value passed to Command(resume=...) is
        # what this call returns when the run is resumed.
        answer = interrupt(payload.model_dump(mode="json"))

    direction = _coerce_direction(answer)
    log.info("human direction received approved=%s tone=%s", direction.approved, direction.tone)

    return {
        "human_direction": direction,
        "awaiting_human": False,
        "trace": [
            f"{NODE}: approved={direction.approved} tone={direction.tone}"
        ],
        "visited": [NODE],
    }


def _coerce_direction(answer: object) -> HumanDirection:
    """Accept whatever the caller resumed with, defensively.

    The resume value crosses an HTTP boundary, so it may be a dict, a bare
    string of free-text direction, or already a `HumanDirection`.
    """
    if isinstance(answer, HumanDirection):
        return answer
    if isinstance(answer, dict):
        try:
            return HumanDirection.model_validate(answer)
        except Exception as exc:
            log.warning("could not validate resume payload (%s); using defaults", exc)
            return HumanDirection(extra_context=str(answer)[:500])
    if isinstance(answer, str) and answer.strip():
        return HumanDirection(extra_context=answer.strip()[:500])
    return HumanDirection()
