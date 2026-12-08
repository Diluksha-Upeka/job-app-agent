"""The fit score must be deterministic, weighted and must-have aware.

These tests pin the scoring *policy*, which is the part of the system a user
is most likely to dispute. No LLM is involved.
"""

from __future__ import annotations

from job_agent.agents.fit_scorer import aggregate_fit
from job_agent.schemas import Criticality, EvidenceStrength, RequirementAssessment, Verdict
from job_agent.state import JobAppState


def _mk(rid, strength, criticality=Criticality.MUST_HAVE, confidence=1.0):
    return RequirementAssessment(
        requirement_id=rid,
        requirement_text=rid,
        criticality=criticality,
        strength=strength,
        confidence=confidence,
    )


def test_is_deterministic(assessments):
    first = aggregate_fit(JobAppState(assessments=assessments))["fit_report"]
    second = aggregate_fit(JobAppState(assessments=assessments))["fit_report"]
    assert first.fit_score == second.fit_score
    assert first.verdict == second.verdict


def test_perfect_match_scores_100():
    items = [_mk("a", EvidenceStrength.STRONG), _mk("b", EvidenceStrength.STRONG)]
    report = aggregate_fit(JobAppState(assessments=items))["fit_report"]
    assert report.fit_score == 100.0
    assert report.verdict is Verdict.STRONG_APPLY


def test_must_haves_outweigh_nice_to_haves():
    """One unmet must-have should cost more than one unmet nice-to-have."""
    unmet_must = [
        _mk("m", EvidenceStrength.NONE),
        _mk("n", EvidenceStrength.STRONG, Criticality.NICE_TO_HAVE),
    ]
    unmet_nice = [
        _mk("m", EvidenceStrength.STRONG),
        _mk("n", EvidenceStrength.NONE, Criticality.NICE_TO_HAVE),
    ]
    score_a = aggregate_fit(JobAppState(assessments=unmet_must))["fit_report"].fit_score
    score_b = aggregate_fit(JobAppState(assessments=unmet_nice))["fit_report"].fit_score
    assert score_a < score_b


def test_low_confidence_discounts_the_rating():
    confident = [_mk("a", EvidenceStrength.STRONG, confidence=1.0)]
    hedged = [_mk("a", EvidenceStrength.STRONG, confidence=0.0)]
    assert (
        aggregate_fit(JobAppState(assessments=hedged))["fit_report"].fit_score
        < aggregate_fit(JobAppState(assessments=confident))["fit_report"].fit_score
    )


def test_blocking_gap_caps_verdict_at_stretch():
    """One unmet must-have among several met ones downgrades to 'stretch'."""
    items = [
        _mk("m1", EvidenceStrength.STRONG),
        _mk("m2", EvidenceStrength.STRONG),
        _mk("m3", EvidenceStrength.NONE),
        *[_mk(f"n{i}", EvidenceStrength.STRONG, Criticality.NICE_TO_HAVE) for i in range(4)],
    ]
    report = aggregate_fit(JobAppState(assessments=items))["fit_report"]
    assert report.blocking_gaps == ["m3"]
    assert report.must_have_coverage > 40  # not bad enough to be an outright skip
    assert report.verdict is Verdict.STRETCH


def test_unmet_must_have_never_yields_an_apply_verdict():
    """The core invariant: a recruiter screen filters on must-haves, so a high
    score driven by nice-to-haves must never read as 'apply'."""
    items = [
        _mk("must", EvidenceStrength.NONE),
        *[_mk(f"n{i}", EvidenceStrength.STRONG, Criticality.NICE_TO_HAVE) for i in range(8)],
    ]
    report = aggregate_fit(JobAppState(assessments=items))["fit_report"]
    assert report.fit_score > 70  # nice-to-haves inflate the raw score
    assert report.verdict not in (Verdict.APPLY, Verdict.STRONG_APPLY)


def test_many_blocking_gaps_means_skip():
    items = [_mk(f"m{i}", EvidenceStrength.NONE) for i in range(3)]
    report = aggregate_fit(JobAppState(assessments=items))["fit_report"]
    assert report.verdict is Verdict.SKIP


def test_empty_assessments_do_not_crash():
    report = aggregate_fit(JobAppState(assessments=[]))["fit_report"]
    assert report.fit_score == 0.0
    assert report.verdict is Verdict.SKIP


def test_buckets_partition_the_requirements(assessments):
    report = aggregate_fit(JobAppState(assessments=assessments))["fit_report"]
    total = len(report.matched) + len(report.partial) + len(report.missing)
    assert total == len(assessments)
    assert "Experience deploying models on Kubernetes" in report.blocking_gaps
