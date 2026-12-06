"""The weak-fit branch: a gap plan instead of a cover letter.

The business case for this node is that the honest answer to "should I apply?"
is sometimes no, and a system that always produces an enthusiastic cover
letter is worth less than one that will tell you not to bother. The supervisor
routes here when the fit score is below threshold or any must-have is unmet.
"""

from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate

from job_agent.llm import ModelTier, structured
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.prompts import GAP_HUMAN, GAP_SYSTEM
from job_agent.schemas import GapAnalysis
from job_agent.state import JobAppState

log = get_logger(__name__)

NODE = "advisor"

_prompt = ChatPromptTemplate.from_messages(
    [("system", GAP_SYSTEM), ("human", GAP_HUMAN)]
)


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {i}" for i in items) or "- none"


def analyze_gaps(state: JobAppState) -> dict:
    with node_span(NODE, log):
        report = state.get("fit_report")
        spec = state.get("job_spec")
        if report is None:
            return {"visited": [NODE]}

        emit("advising", "Building a gap-closing plan...")
        chain = _prompt | structured(GapAnalysis, tier=ModelTier.HEAVY)
        analysis: GapAnalysis = chain.invoke(
            {
                "title": spec.title if spec else "the role",
                "company": spec.company if spec else "the company",
                "fit_score": f"{report.fit_score:.0f}",
                "verdict": report.verdict.value,
                "must_have_coverage": f"{report.must_have_coverage:.0f}",
                "blocking_gaps": _bullets(report.blocking_gaps),
                "partial": _bullets(report.partial),
                "matched": _bullets(report.matched),
            }
        )

        emit(
            "advising",
            f"{len(analysis.remedies)} gaps mapped; "
            f"recommendation: {analysis.recommended_verdict.value.replace('_', ' ')}.",
            remedies=len(analysis.remedies),
        )
        return {
            "gap_analysis": analysis,
            "trace": [
                f"{NODE}: {len(analysis.remedies)} remedies, "
                f"verdict={analysis.recommended_verdict.value}"
            ],
            "visited": [NODE],
        }
