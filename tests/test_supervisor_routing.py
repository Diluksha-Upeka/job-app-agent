"""Routing policy. `_guardrails` is pure, so the whole policy is testable.

An LLM router that can skip scoring, loop forever, or ignore a human's
rejection is a production incident. These tests pin the bounds it cannot
cross.
"""

from __future__ import annotations

from job_agent.agents.supervisor import _guardrails, supervise
from job_agent.schemas import (
    EvidenceStrength,
    FitReport,
    HumanDirection,
    NextStep,
    RequirementAssessment,
    Verdict,
)
from job_agent.state import JobAppState


def _scored(job_spec, **extra) -> JobAppState:
    """State in which every requirement already has an assessment.

    The scoring gate is a hard precondition for every later branch, so a
    routing test that skips it only ever sees SCORE_REQUIREMENTS.
    """
    assessments = [
        RequirementAssessment(
            requirement_id=r.id,
            requirement_text=r.text,
            criticality=r.criticality,
            strength=EvidenceStrength.STRONG,
        )
        for r in job_spec.requirements
    ]
    base = JobAppState(job_spec=job_spec, assessments=assessments, visited=[])
    base.update(extra)
    return base


def _report(score=75.0, blocking=None, verdict=Verdict.APPLY, partial=None):
    return FitReport(
        fit_score=score,
        must_have_coverage=score,
        nice_to_have_coverage=score,
        verdict=verdict,
        blocking_gaps=blocking or [],
        partial=partial or [],
    )


def test_scoring_is_mandatory_before_anything_else(job_spec):
    legal, default = _guardrails(JobAppState(job_spec=job_spec))
    assert legal == [NextStep.SCORE_REQUIREMENTS]
    assert default is NextStep.SCORE_REQUIREMENTS


def test_weak_fit_routes_to_advisor(job_spec):
    state = _scored(job_spec, fit_report=_report(score=30.0))
    legal, default = _guardrails(state)
    assert default is NextStep.ADVISE
    assert NextStep.WRITE_LETTER not in legal


def test_blocking_gap_routes_to_advisor_even_with_high_score(job_spec):
    state = _scored(job_spec, fit_report=_report(score=88.0, blocking=["k8s"]))
    _, default = _guardrails(state)
    assert default is NextStep.ADVISE


def test_advisor_is_not_revisited(job_spec):
    """Prevents the supervisor <-> advisor infinite loop."""
    state = _scored(job_spec, fit_report=_report(score=30.0), visited=["advisor"])
    legal, _ = _guardrails(state)
    assert NextStep.ADVISE not in legal


def test_strong_fit_can_write_without_advising(job_spec):
    state = _scored(job_spec, fit_report=_report(score=90.0))
    legal, _ = _guardrails(state)
    assert NextStep.WRITE_LETTER in legal
    assert NextStep.ADVISE not in legal


def test_human_rejection_stops_generation(job_spec):
    state = _scored(
        job_spec,
        fit_report=_report(score=90.0),
        human_direction=HumanDirection(approved=False),
    )
    legal, default = _guardrails(state)
    assert NextStep.WRITE_LETTER not in legal
    assert default is NextStep.FINALIZE


def test_human_can_skip_resume_tailoring(job_spec):
    state = _scored(
        job_spec,
        fit_report=_report(score=90.0, partial=["something"]),
        human_direction=HumanDirection(skip_resume_tailoring=True),
    )
    legal, _ = _guardrails(state)
    assert NextStep.TAILOR_RESUME not in legal


def test_letter_is_not_written_twice(job_spec):
    state = _scored(
        job_spec, fit_report=_report(score=90.0), visited=["cover_letter_writer"]
    )
    legal, _ = _guardrails(state)
    assert NextStep.WRITE_LETTER not in legal


def test_finalize_is_always_reachable(job_spec):
    for state in (
        JobAppState(),
        _scored(job_spec, fit_report=_report()),
        _scored(job_spec, fit_report=_report(score=10.0)),
    ):
        legal, _ = _guardrails(state)
        assert NextStep.FINALIZE in legal


def test_illegal_llm_choice_is_overridden(fake_llm, job_spec):
    """The model asks to write a letter despite a blocking must-have gap."""
    fake_llm.routing_override = NextStep.WRITE_LETTER
    state = _scored(job_spec, fit_report=_report(score=30.0, blocking=["k8s"]))
    command = supervise(state)
    assert command.goto == "advisor"
    assert "override" in command.update["routing_rationale"]


def test_single_legal_option_skips_the_llm_call(fake_llm, job_spec):
    """Don't pay for a decision that has already been made."""
    supervise(JobAppState(job_spec=job_spec))
    assert fake_llm.count("RoutingDecision") == 0


def test_unscored_requirements_force_another_scoring_wave(job_spec):
    """A posting longer than `max_concurrent_scorers` needs several passes.

    Routing on "is there a fit report?" would leave the surplus requirements
    permanently unassessed while still reporting a score.
    """
    partial = [
        RequirementAssessment(
            requirement_id=r.id, strength=EvidenceStrength.STRONG
        )
        for r in job_spec.requirements[:2]
    ]
    state = JobAppState(
        job_spec=job_spec,
        assessments=partial,
        fit_report=_report(score=90.0),
        scoring_waves=1,
        visited=[],
    )
    legal, default = _guardrails(state)
    assert legal == [NextStep.SCORE_REQUIREMENTS]
    assert default is NextStep.SCORE_REQUIREMENTS


def test_scoring_loop_is_bounded(job_spec):
    """A pathological posting must not loop forever."""
    state = JobAppState(
        job_spec=job_spec,
        assessments=[],
        fit_report=_report(score=90.0),
        scoring_waves=99,
        visited=[],
    )
    legal, _ = _guardrails(state)
    assert NextStep.SCORE_REQUIREMENTS not in legal


def test_fully_scored_state_moves_past_scoring(job_spec):
    legal, _ = _guardrails(_scored(job_spec, fit_report=_report(score=90.0)))
    assert NextStep.SCORE_REQUIREMENTS not in legal
