"""Builds the evidence bundle the writer is allowed to draw on.

This is the project's main hallucination control. The writer never sees the
raw resume -- it sees only the quotes that scoring workers actually extracted
and attributed to a requirement. A claim the letter makes can therefore always
be traced back to a line in the resume, and the critic is handed the same
bundle so it can flag anything that is not in it.
"""

from __future__ import annotations

from job_agent.schemas import EvidenceStrength, RequirementAssessment


def build_evidence_bundle(
    assessments: list[RequirementAssessment], *, max_items: int = 12
) -> str:
    """Render attributed, quotable evidence as a compact prompt block."""
    usable = [
        a
        for a in assessments
        if a.strength is not EvidenceStrength.NONE and a.evidence.strip()
    ]
    # Strongest and most confident first, so truncation drops the weakest.
    usable.sort(
        key=lambda a: (a.strength is not EvidenceStrength.STRONG, -a.confidence)
    )

    if not usable:
        return "- (no quotable evidence was extracted; stay general and claim nothing specific)"

    lines = [
        f"- [{a.strength.value}] {a.requirement_text or a.requirement_id}: \"{a.evidence.strip()}\""
        for a in usable[:max_items]
    ]
    return "\n".join(lines)
