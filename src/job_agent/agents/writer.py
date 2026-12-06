"""Cover-letter generation, on first pass and on revision.

The node is revision-aware: the same function serves the first draft and every
critic-driven rewrite, switching prompt template based on whether a critique
exists. Keeping both paths in one node means the reflection loop is a real
cycle in the graph rather than a duplicated node.
"""

from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate

from job_agent.agents.evidence import build_evidence_bundle
from job_agent.llm import ModelTier, structured
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.prompts import WRITER_HUMAN, WRITER_REVISION_HUMAN, WRITER_SYSTEM
from job_agent.schemas import CoverLetter, HumanDirection
from job_agent.state import JobAppState

log = get_logger(__name__)

NODE = "cover_letter_writer"

_first_pass = ChatPromptTemplate.from_messages(
    [("system", WRITER_SYSTEM), ("human", WRITER_HUMAN)]
)
_revision = ChatPromptTemplate.from_messages(
    [("system", WRITER_SYSTEM), ("human", WRITER_REVISION_HUMAN)]
)


def write_cover_letter(state: JobAppState) -> dict:
    with node_span(NODE, log):
        spec = state.get("job_spec")
        report = state.get("fit_report")
        critique = state.get("critique")
        direction: HumanDirection = state.get("human_direction") or HumanDirection()
        revision = int(state.get("revision_count", 0))
        evidence = build_evidence_bundle(state.get("assessments", []))

        title = spec.title if spec else "the role"
        company = spec.company if spec else "the company"

        if critique is not None and not critique.approved:
            emit(
                "writing",
                f"Revising the letter (pass {revision + 1}) to fix "
                f"{len(critique.required_fixes)} issues...",
                revision=revision + 1,
            )
            chain = _revision | structured(
                CoverLetter, tier=ModelTier.HEAVY, creative=True
            )
            letter: CoverLetter = chain.invoke(
                {
                    "required_fixes": "\n".join(f"- {f}" for f in critique.required_fixes)
                    or "- tighten the prose",
                    "cliches": ", ".join(critique.verbatim_cliches) or "none flagged",
                    "previous_draft": state.get("cover_letter", ""),
                    "title": title,
                    "company": company,
                    "evidence": evidence,
                    "tone": direction.tone,
                }
            )
        else:
            emit("writing", "Drafting your cover letter...")
            chain = _first_pass | structured(
                CoverLetter, tier=ModelTier.HEAVY, creative=True
            )
            candidate = state.get("candidate")
            letter = chain.invoke(
                {
                    "title": title,
                    "company": company,
                    "culture_signals": ", ".join(spec.culture_signals) if spec else "unknown",
                    "candidate_name": (candidate.name if candidate else None) or "the candidate",
                    "matched": ", ".join(report.matched[:6]) if report else "unknown",
                    "gaps": ", ".join(report.blocking_gaps[:3]) if report else "none identified",
                    "evidence": evidence,
                    "tone": direction.tone,
                    "emphasise": ", ".join(direction.emphasise) or "the strongest matches",
                    "avoid": ", ".join(direction.avoid) or "nothing in particular",
                    "extra_context": direction.extra_context or "none",
                }
            )

        rendered = letter.render()
        words = len(rendered.split())
        emit("writing", f"Draft ready ({words} words).", word_count=words)

        return {
            "cover_letter": rendered,
            "revision_count": revision + 1,
            "revision_history": [
                {
                    "revision": revision + 1,
                    "word_count": words,
                    "triggered_by": (
                        "critique" if critique and not critique.approved else "first_draft"
                    ),
                }
            ],
            "trace": [f"{NODE}: draft {revision + 1} ({words} words)"],
            "visited": [NODE],
        }
