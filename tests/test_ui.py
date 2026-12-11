"""Streamlit UI: the three-phase flow end to end, and output escaping."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest
from ui import components as ui

from job_agent.schemas import Criticality, EvidenceStrength, RequirementAssessment

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def _button(at: AppTest, text: str):
    return next(b for b in at.button if text in b.label)


def _html(at: AppTest) -> str:
    return "\n".join(str(getattr(el, "proto", "")) for el in at.get("html"))


def test_analyse_review_write_flow(fake_llm, job_text, resume_text):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert at.session_state.phase == "input"

    at.text_area[0].input(job_text)
    at.text_area[1].input(resume_text)
    _button(at, "Analyse").click().run()

    assert not at.exception
    assert at.session_state.phase == "review"
    assert "ja-ring" in _html(at)

    _button(at, "Write it").click().run()

    assert not at.exception
    assert at.session_state.phase == "done"
    rendered = _html(at)
    assert "ja-ev" in rendered  # evidence cards
    assert "ja-paper" in rendered  # cover letter
    assert at.session_state.result["status"] == "complete"


def test_missing_job_posting_shows_an_error(fake_llm, resume_text):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_area[1].input(resume_text)
    _button(at, "Analyse").click().run()

    assert at.session_state.phase == "input"
    assert "Add a job posting" in _html(at)
    assert fake_llm.calls == []


def test_model_output_is_escaped():
    hostile = RequirementAssessment(
        requirement_id="x",
        requirement_text="<script>alert(1)</script>",
        criticality=Criticality.MUST_HAVE,
        strength=EvidenceStrength.STRONG,
        confidence=0.9,
        evidence='<img src=x onerror="alert(1)">',
        reasoning="ok",
    )
    html = ui.evidence([hostile])
    assert "<script>" not in html
    assert "<img" not in html
    assert "&lt;script&gt;" in html


def test_pipeline_marks_skipped_stages():
    events = [{"phase": "intake"}, {"phase": "routing"}, {"phase": "finalizing"}]
    html = ui.pipeline(events, running=False)
    assert html.count("is-skipped") == 5  # Parse, Score, Review, Write, Critique
    assert "Complete" in html


def test_scorecard_accepts_plain_dicts():
    report = {"verdict": "stretch", "fit_score": 61.4, "must_have_coverage": 50, "nice_to_have_coverage": 80}
    html = ui.scorecard(report, "ML Engineer", "Acme & Co")
    assert "Stretch" in html and "61" in html and "Acme &amp; Co" in html


def test_sidebar_renders_settings():
    settings = SimpleNamespace(
        model_heavy="h", model_fast="f", model_fallback="b", fit_score_threshold=55.0,
        critic_pass_threshold=8.0, max_revision_cycles=2, enable_human_review=True,
    )
    assert "thread-1" in ui.sidebar(settings, "thread-1")


def test_stylesheet_survives_the_html_sanitizer():
    # st.html drops a whole <style> block whose text contains '<' followed by a
    # letter or '/', which silently unstyles the entire app.
    import re

    from ui.theme import CSS

    body = CSS.strip().removeprefix("<style>").removesuffix("</style>")
    assert not re.search(r"<[/\w]", body)
