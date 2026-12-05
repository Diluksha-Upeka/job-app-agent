"""The reduce step: turn per-requirement assessments into one `FitReport`.

This node contains **no LLM call**, and that is the point. A hiring-fit number
that changes between identical runs is useless, and asking a model to average
its own judgements is the least reliable way to get one. The assessments are
LLM-produced; the arithmetic over them is deterministic, auditable and free.

Must-haves are weighted 3x nice-to-haves, and each assessment is additionally
weighted by the worker's own confidence -- a hedged 'partial' counts for less
than a confident one.
"""

from __future__ import annotations

from job_agent.config import get_settings
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.schemas import (
    Criticality,
    EvidenceStrength,
    FitReport,
    RequirementAssessment,
    Verdict,
)
from job_agent.state import JobAppState

log = get_logger(__name__)

NODE = "fit_scorer"

MUST_HAVE_WEIGHT = 3.0
NICE_TO_HAVE_WEIGHT = 1.0
# A worker's confidence is squashed into this band so that low confidence
# discounts a rating without erasing it entirely.
MIN_CONFIDENCE_FACTOR = 0.6


def _coverage(items: list[RequirementAssessment]) -> float:
    if not items:
        return 0.0
    return 100.0 * sum(a.credit for a in items) / len(items)


def _weighted_score(assessments: list[RequirementAssessment]) -> float:
    total_weight = 0.0
    earned = 0.0
    for a in assessments:
        base = (
            MUST_HAVE_WEIGHT
            if a.criticality is Criticality.MUST_HAVE
            else NICE_TO_HAVE_WEIGHT
        )
        confidence_factor = MIN_CONFIDENCE_FACTOR + (1 - MIN_CONFIDENCE_FACTOR) * a.confidence
        total_weight += base
        earned += base * a.credit * confidence_factor
    return 100.0 * earned / total_weight if total_weight else 0.0


def _verdict(score: float, must_have_coverage: float, blocking: int) -> Verdict:
    """Blocking must-have gaps dominate the headline score.

    An 80% score with two unmet must-haves is not an 'apply' -- the score is
    high because the nice-to-haves landed, and a recruiter screen will still
    filter it out.
    """
    if blocking >= 3 or must_have_coverage < 40:
        return Verdict.SKIP
    if blocking >= 1:
        return Verdict.STRETCH
    if score >= 80:
        return Verdict.STRONG_APPLY
    if score >= 60:
        return Verdict.APPLY
    return Verdict.STRETCH


def aggregate_fit(state: JobAppState) -> dict:
    with node_span(NODE, log):
        assessments = state.get("assessments", [])
        if not assessments:
            report = FitReport(
                fit_score=0.0,
                must_have_coverage=0.0,
                nice_to_have_coverage=0.0,
                verdict=Verdict.SKIP,
            )
            return {
                "fit_report": report,
                "trace": [f"{NODE}: no assessments to aggregate"],
                "visited": [NODE],
            }

        emit("aggregating", "Computing fit score...")

        must = [a for a in assessments if a.criticality is Criticality.MUST_HAVE]
        nice = [a for a in assessments if a.criticality is Criticality.NICE_TO_HAVE]

        blocking = [
            a.requirement_text or a.requirement_id
            for a in must
            if a.strength is EvidenceStrength.NONE
        ]
        score = _weighted_score(assessments)
        must_cov = _coverage(must)
        nice_cov = _coverage(nice)

        report = FitReport(
            fit_score=round(score, 1),
            must_have_coverage=round(must_cov, 1),
            nice_to_have_coverage=round(nice_cov, 1),
            verdict=_verdict(score, must_cov, len(blocking)),
            matched=[
                a.requirement_text or a.requirement_id
                for a in assessments
                if a.strength is EvidenceStrength.STRONG
            ],
            partial=[
                a.requirement_text or a.requirement_id
                for a in assessments
                if a.strength is EvidenceStrength.PARTIAL
            ],
            missing=[
                a.requirement_text or a.requirement_id
                for a in assessments
                if a.strength is EvidenceStrength.NONE
            ],
            blocking_gaps=blocking,
        )

        settings = get_settings()
        emit(
            "aggregating",
            f"Fit score {report.fit_score:.0f}% -- {report.verdict.value.replace('_', ' ')}.",
            fit_score=report.fit_score,
            verdict=str(report.verdict),
            below_threshold=report.fit_score < settings.fit_score_threshold,
        )
        return {
            "fit_report": report,
            "trace": [
                f"{NODE}: score={report.fit_score:.1f} verdict={report.verdict.value} "
                f"blocking={len(blocking)}"
            ],
            "visited": [NODE],
        }
