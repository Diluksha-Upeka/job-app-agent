"""Hallucination controls: the evidence bundle and the bullet verifier."""

from __future__ import annotations

from job_agent.agents.evidence import build_evidence_bundle
from job_agent.agents.resume_tailor import TailorState, _verify
from job_agent.schemas import EvidenceStrength, RequirementAssessment, ResumeBullet, TailoredResume


def test_bundle_excludes_unsupported_requirements(assessments):
    bundle = build_evidence_bundle(assessments)
    assert "PyTorch ranking model" in bundle
    # Kubernetes was rated `none` with no quote -- it must not appear as evidence.
    assert "Kubernetes" not in bundle


def test_bundle_warns_when_nothing_is_quotable():
    bundle = build_evidence_bundle(
        [RequirementAssessment(requirement_id="a", strength=EvidenceStrength.NONE)]
    )
    assert "claim nothing specific" in bundle


def test_bundle_puts_strong_evidence_first(assessments):
    lines = build_evidence_bundle(assessments).splitlines()
    assert lines[0].startswith("- [strong]")


def test_bundle_is_truncated(assessments):
    many = assessments * 10
    assert len(build_evidence_bundle(many, max_items=3).splitlines()) == 3


def test_verifier_drops_bullets_with_invented_numbers():
    """The classic resume-tailoring failure: a figure that is not in the resume."""
    draft = TailoredResume(
        rewritten_bullets=[
            ResumeBullet(
                original="Containerised training jobs with Docker",
                rewritten="Containerised training jobs across 47 clusters",
            )
        ]
    )
    result = _verify(TailorState(draft=draft, resume_text="Containerised training jobs with Docker"))
    assert result["tailored_resume"].rewritten_bullets == []


def test_verifier_keeps_numbers_present_in_the_original():
    draft = TailoredResume(
        rewritten_bullets=[
            ResumeBullet(
                original="Served 4M requests/day",
                rewritten="Shipped a model serving 4M requests/day",
            )
        ]
    )
    result = _verify(TailorState(draft=draft, resume_text="Served 4M requests/day"))
    assert len(result["tailored_resume"].rewritten_bullets) == 1


def test_verifier_keeps_numbers_found_elsewhere_in_the_resume():
    draft = TailoredResume(
        rewritten_bullets=[
            ResumeBullet(original="Wrote SQL transformations", rewritten="Wrote 200+ SQL transformations")
        ]
    )
    result = _verify(
        TailorState(draft=draft, resume_text="Authored 200+ SQL transformations in dbt")
    )
    assert len(result["tailored_resume"].rewritten_bullets) == 1


def test_verifier_handles_a_missing_draft():
    assert _verify(TailorState())["tailored_resume"].rewritten_bullets == []


def test_tailoring_survives_module_eviction(fake_llm, job_spec, resume_text, monkeypatch):
    # Streamlit's file watcher deletes edited modules from sys.modules while the
    # server keeps running. Compiling the subgraph then raised NameError
    # because its string annotations could no longer be resolved.
    import sys

    import job_agent.agents.resume_tailor as rt

    monkeypatch.delitem(sys.modules, rt.__name__)

    out = rt.tailor_resume({"job_spec": job_spec, "resume_text": resume_text})

    assert out["tailored_resume"].rewritten_bullets
