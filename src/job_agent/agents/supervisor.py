"""The supervisor: an LLM router that returns `Command(goto=...)`.

Two design choices worth calling out, because they are the difference between
a demo supervisor and one you would run in production:

1. **It returns `Command`, not a state key.** The node updates state *and*
   names its successor in one object, so routing logic lives with the decision
   instead of being spread across a separate conditional-edge function.

2. **The LLM's choice is bounded, not trusted.** `_guardrails` computes the
   set of steps that are legal given the current state, and the model's answer
   is only honoured if it falls inside that set. An LLM router that can loop
   forever or skip the scoring step is a production incident; this one cannot.
   If the model picks an illegal step we fall back to the deterministic choice
   and record the override in the trace.
"""

from __future__ import annotations

from typing import Literal

from langchain_core.prompts import ChatPromptTemplate
from langgraph.types import Command

from job_agent.config import get_settings
from job_agent.llm import ModelTier, structured
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.prompts import SUPERVISOR_HUMAN, SUPERVISOR_SYSTEM
from job_agent.schemas import NextStep, RoutingDecision, Verdict
from job_agent.state import JobAppState

log = get_logger(__name__)

NODE = "supervisor"

# Maps the supervisor's action space onto real graph nodes.
_STEP_TO_NODE: dict[NextStep, str] = {
    NextStep.SCORE_REQUIREMENTS: "scoring_gate",
    NextStep.ADVISE: "advisor",
    NextStep.TAILOR_RESUME: "resume_tailor",
    NextStep.WRITE_LETTER: "human_review",
    NextStep.FINALIZE: "finalize",
}

# Belt-and-braces bound on the scoring loop. Each wave assesses at least one
# requirement, so this can only be reached by a pathological posting.
_MAX_SCORING_WAVES = 10

Destination = Literal[
    "scoring_gate", "advisor", "resume_tailor", "human_review", "finalize"
]

_prompt = ChatPromptTemplate.from_messages(
    [("system", SUPERVISOR_SYSTEM), ("human", SUPERVISOR_HUMAN)]
)


def _guardrails(state: JobAppState) -> tuple[list[NextStep], NextStep]:
    """Return (legal steps, deterministic default).

    This function is pure and fully unit-testable -- the routing policy can be
    verified without an API key.
    """
    settings = get_settings()
    spec = state.get("job_spec")
    report = state.get("fit_report")
    visited = set(state.get("visited", []))
    direction = state.get("human_direction")

    # Hard gate: nothing proceeds until every requirement has an assessment.
    # `max_concurrent_scorers` caps the width of one Send() wave, so a posting
    # with more requirements than the cap needs several passes through the
    # scoring branch. Routing on "is the report populated?" would silently
    # leave the surplus requirements unassessed.
    if spec is not None and spec.requirements:
        scored = {a.requirement_id for a in state.get("assessments", [])}
        unscored = [r for r in spec.requirements if r.id not in scored]
        waves = int(state.get("scoring_waves", 0))
        if unscored and waves < _MAX_SCORING_WAVES:
            return [NextStep.SCORE_REQUIREMENTS], NextStep.SCORE_REQUIREMENTS

    if report is None:
        return [NextStep.FINALIZE], NextStep.FINALIZE

    # The human explicitly declined to proceed.
    if direction is not None and not direction.approved:
        return [NextStep.ADVISE, NextStep.FINALIZE], NextStep.FINALIZE

    legal: list[NextStep] = []
    weak = (
        report.fit_score < settings.fit_score_threshold
        or report.verdict is Verdict.SKIP
        or bool(report.blocking_gaps)
    )

    if weak and "advisor" not in visited:
        legal.append(NextStep.ADVISE)

    if not weak or "advisor" in visited:
        skip_tailor = bool(direction and direction.skip_resume_tailoring)
        if "resume_tailor" not in visited and not skip_tailor and report.partial:
            legal.append(NextStep.TAILOR_RESUME)
        if "cover_letter_writer" not in visited:
            legal.append(NextStep.WRITE_LETTER)

    legal.append(NextStep.FINALIZE)

    # The deterministic default is the first legal step: advise when weak,
    # otherwise tailor, otherwise write, otherwise finish.
    return legal, legal[0]


def supervise(state: JobAppState) -> Command[Destination]:
    with node_span(NODE, log):
        legal, default = _guardrails(state)

        # A single legal option needs no model call -- don't pay for a
        # decision that has already been made.
        if len(legal) == 1:
            chosen, rationale = default, "only legal step"
        else:
            spec = state.get("job_spec")
            report = state.get("fit_report")
            direction = state.get("human_direction")
            artifacts = [
                name
                for name, key in (
                    ("gap_analysis", "gap_analysis"),
                    ("tailored_resume", "tailored_resume"),
                    ("cover_letter", "cover_letter"),
                )
                if state.get(key)
            ]
            emit("routing", "Deciding the next step...")
            try:
                chain = _prompt | structured(RoutingDecision, tier=ModelTier.FAST)
                decision: RoutingDecision = chain.invoke(
                    {
                        "title": spec.title if spec else "unknown",
                        "company": spec.company if spec else "unknown",
                        "n_requirements": len(spec.requirements) if spec else 0,
                        "n_assessments": len(state.get("assessments", [])),
                        "fit_score": f"{report.fit_score:.0f}" if report else "n/a",
                        "blocking_gaps": ", ".join(report.blocking_gaps) if report else "none",
                        "visited": ", ".join(state.get("visited", [])) or "none",
                        "artifacts": ", ".join(artifacts) or "none",
                        "human_direction": (
                            direction.model_dump_json() if direction else "none given"
                        ),
                        "allowed_steps": ", ".join(s.value for s in legal),
                    }
                )
            except Exception as exc:
                log.warning("supervisor LLM failed, using deterministic route: %s", exc)
                chosen, rationale = default, f"llm failed ({type(exc).__name__})"
            else:
                if decision.next_step in legal:
                    chosen, rationale = decision.next_step, decision.rationale
                else:
                    log.warning(
                        "supervisor chose illegal step %s; legal=%s -> overriding",
                        decision.next_step,
                        [s.value for s in legal],
                    )
                    chosen = default
                    rationale = (
                        f"override: model chose {decision.next_step.value}, "
                        f"which is not legal here"
                    )

        destination = _STEP_TO_NODE[chosen]
        emit(
            "routing",
            f"Next: {chosen.value.replace('_', ' ')}.",
            next_step=chosen.value,
            rationale=rationale,
        )

        # `Command` carries the state update and the goto together.
        return Command(
            goto=destination,
            update={
                "next_step": chosen.value,
                "routing_rationale": rationale,
                "trace": [f"{NODE}: -> {chosen.value} ({rationale})"],
                "visited": [NODE],
            },
        )
