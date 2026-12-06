"""The evaluator half of the evaluator-optimizer (reflection) loop.

A separate critic node beats asking the writer to self-check, because the
writer is primed to defend what it just produced. Giving the critic the same
evidence bundle -- and nothing else -- lets it do the one check that matters
most: flag any claim the letter makes that the evidence does not support.

The loop is bounded by `max_revision_cycles`. An unbounded reflection loop is
how a graph runs up an unbounded bill.
"""

from __future__ import annotations

from typing import Literal

from langchain_core.prompts import ChatPromptTemplate

from job_agent.agents.evidence import build_evidence_bundle
from job_agent.config import get_settings
from job_agent.llm import ModelTier, structured
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.prompts import CRITIC_HUMAN, CRITIC_SYSTEM
from job_agent.schemas import Critique, HumanDirection
from job_agent.state import JobAppState

log = get_logger(__name__)

NODE = "critic"


def critique_letter(state: JobAppState) -> dict:
    settings = get_settings()
    with node_span(NODE, log):
        letter = state.get("cover_letter", "")
        if not letter:
            return {"visited": [NODE]}

        spec = state.get("job_spec")
        direction: HumanDirection = state.get("human_direction") or HumanDirection()

        emit("critiquing", "Reviewing the draft against the evidence...")

        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", CRITIC_SYSTEM.replace("{threshold}", str(settings.critic_pass_threshold))),
                ("human", CRITIC_HUMAN),
            ]
        )
        chain = prompt | structured(Critique, tier=ModelTier.HEAVY)

        try:
            critique: Critique = chain.invoke(
                {
                    "title": spec.title if spec else "the role",
                    "company": spec.company if spec else "the company",
                    "tone": direction.tone,
                    "evidence": build_evidence_bundle(state.get("assessments", [])),
                    "letter": letter,
                }
            )
        except Exception as exc:
            # If the critic itself fails, ship the draft rather than looping.
            log.warning("critic failed, accepting current draft: %s", exc)
            return {
                "critique": Critique(overall_score=0.0, approved=True),
                "errors": [{"node": NODE, "error": str(exc)[:300]}],
                "trace": [f"{NODE}: failed, accepting draft"],
                "visited": [NODE],
            }

        # Trust the numeric score over the model's own `approved` flag; models
        # are inconsistent about setting booleans in line with their scores.
        critique.approved = critique.overall_score >= settings.critic_pass_threshold

        emit(
            "critiquing",
            f"Critic scored the draft {critique.overall_score:.1f}/10"
            + ("; approved." if critique.approved else f"; {len(critique.required_fixes)} fixes needed."),
            score=critique.overall_score,
            approved=critique.approved,
        )
        return {
            "critique": critique,
            "trace": [
                f"{NODE}: score={critique.overall_score:.1f} approved={critique.approved}"
            ],
            "visited": [NODE],
        }


def should_revise(state: JobAppState) -> Literal["cover_letter_writer", "finalize"]:
    """Conditional edge closing the reflection cycle.

    Returns the writer to loop, or `finalize` to exit. Both the approval flag
    and the revision cap are checked here so the cycle provably terminates.
    """
    settings = get_settings()
    critique = state.get("critique")
    revisions = int(state.get("revision_count", 0))

    if critique is None or critique.approved:
        return "finalize"
    if revisions >= settings.max_revision_cycles:
        log.info("revision cap (%d) reached; shipping current draft", settings.max_revision_cycles)
        return "finalize"
    return "cover_letter_writer"
