"""Streamlit front end.

Consumes the graph's `custom` progress stream directly (no HTTP hop), and
drives the human-in-the-loop interrupt with a form. `thread_id` is held in
session state, which is what makes the two-phase run -- analyse, then
review-and-write -- work across reruns.
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent / "src"))

from langgraph.types import Command

from job_agent.config import get_settings
from job_agent.runtime import get_graph, make_config, new_thread_id, start_state
from job_agent.schemas import Verdict
from job_agent.tools.resume_io import ResumeReadError, extract_resume_text

st.set_page_config(page_title="Job Application Agent", page_icon="🎯", layout="wide")

VERDICT_STYLE = {
    Verdict.STRONG_APPLY: ("Strong apply", "#1a7f37"),
    Verdict.APPLY: ("Apply", "#1f6feb"),
    Verdict.STRETCH: ("Stretch", "#9a6700"),
    Verdict.SKIP: ("Skip", "#cf222e"),
}


# --------------------------------------------------------------------------- #
# Setup
# --------------------------------------------------------------------------- #
@st.cache_resource(show_spinner=False)
def _graph():
    """Compiled once per process, not once per rerun."""
    return get_graph()


def _init_state() -> None:
    st.session_state.setdefault("thread_id", None)
    st.session_state.setdefault("phase", "input")  # input | review | done
    st.session_state.setdefault("interrupt", None)
    st.session_state.setdefault("result", None)
    st.session_state.setdefault("events", [])


_init_state()

try:
    settings = get_settings()
except Exception as exc:
    st.error(
        "**Configuration error.** Copy `.env.example` to `.env` and set a real "
        f"`GROQ_API_KEY`.\n\n```\n{exc}\n```"
    )
    st.stop()


# --------------------------------------------------------------------------- #
# Run helpers
# --------------------------------------------------------------------------- #
def _consume(payload, config, status_box) -> None:
    """Stream one leg of the run, rendering progress and capturing the outcome."""
    graph = _graph()
    st.session_state.events = []
    interrupt = None

    for mode, chunk in graph.stream(
        payload, config, stream_mode=["custom", "updates"]
    ):
        if mode == "custom":
            st.session_state.events.append(chunk)
            status_box.write(f"{chunk['message']}")
        elif mode == "updates" and "__interrupt__" in chunk:
            interrupts = chunk["__interrupt__"]
            interrupt = interrupts[0].value if interrupts else None

    snapshot = graph.get_state(config)
    st.session_state.result = snapshot.values

    if interrupt is not None:
        st.session_state.interrupt = interrupt
        st.session_state.phase = "review"
    else:
        st.session_state.interrupt = None
        st.session_state.phase = "done"


def _reset() -> None:
    for key in ("thread_id", "interrupt", "result", "events"):
        st.session_state[key] = None if key != "events" else []
    st.session_state.phase = "input"


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.subheader("Run configuration")
    st.caption(
        f"**Models**\n\n- heavy: `{settings.model_heavy}`\n"
        f"- fast: `{settings.model_fast}`\n- fallback: `{settings.model_fallback}`"
    )
    st.caption(
        f"**Thresholds**\n\n- advise below: {settings.fit_score_threshold:.0f}%\n"
        f"- critic passes at: {settings.critic_pass_threshold:.0f}/10\n"
        f"- max revisions: {settings.max_revision_cycles}"
    )
    if st.session_state.thread_id:
        st.caption(f"**Thread**\n\n`{st.session_state.thread_id}`")
    if st.button("Start over", use_container_width=True):
        _reset()
        st.rerun()

    with st.expander("Graph topology"):
        st.code(_graph().get_graph().draw_mermaid(), language="mermaid")


st.title("Job Application Agent")
st.caption(
    "A posting and your resume in; a grounded fit score, a gap plan, and a "
    "cover letter the agent has already critiqued out."
)


# --------------------------------------------------------------------------- #
# Phase 1: input
# --------------------------------------------------------------------------- #
if st.session_state.phase == "input":
    left, right = st.columns(2)

    with left:
        st.subheader("Job posting")
        job_input = st.text_area(
            "Paste the job description, or a URL",
            height=280,
            placeholder="https://boards.greenhouse.io/... or paste the full text",
            label_visibility="collapsed",
        )
        st.caption(
            "URLs work for most ATS boards. LinkedIn and Indeed block automated "
            "fetching -- paste the text for those."
        )

    with right:
        st.subheader("Your resume")
        upload = st.file_uploader("Upload a PDF or TXT", type=["pdf", "txt", "md"])
        resume_paste = st.text_area(
            "...or paste it",
            height=180,
            placeholder="Paste your resume text",
            label_visibility="collapsed",
        )

    if st.button("Analyse", type="primary", use_container_width=True):
        try:
            resume_text = extract_resume_text(
                pasted=resume_paste,
                file_bytes=upload.getvalue() if upload else None,
                filename=upload.name if upload else None,
            )
        except ResumeReadError as exc:
            st.error(str(exc))
            st.stop()

        if not job_input.strip():
            st.error("Add a job posting URL or paste the description.")
            st.stop()

        st.session_state.thread_id = new_thread_id()
        config = make_config(st.session_state.thread_id)
        with st.status("Running the agent pipeline...", expanded=True) as status:
            _consume(start_state(job_input, resume_text), config, status)
            status.update(label="Analysis complete", state="complete")
        st.rerun()


# --------------------------------------------------------------------------- #
# Phase 2: human review (the interrupt)
# --------------------------------------------------------------------------- #
if st.session_state.phase == "review" and st.session_state.interrupt:
    payload = st.session_state.interrupt
    report = payload["fit_report"]

    st.subheader(f"{payload['job_title']} — {payload['company']}")

    verdict = Verdict(report["verdict"])
    label, colour = VERDICT_STYLE[verdict]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Fit score", f"{report['fit_score']:.0f}%")
    c2.metric("Must-have coverage", f"{report['must_have_coverage']:.0f}%")
    c3.metric("Nice-to-have", f"{report['nice_to_have_coverage']:.0f}%")
    c4.markdown(
        f"**Verdict**\n\n<span style='color:{colour};font-size:1.6rem;"
        f"font-weight:600'>{label}</span>",
        unsafe_allow_html=True,
    )

    if payload["blocking_gaps"]:
        st.warning(
            "**Unmet must-haves** — these are what a recruiter screen filters on:\n\n"
            + "\n".join(f"- {g}" for g in payload["blocking_gaps"])
        )

    st.divider()
    st.subheader("Your direction")
    st.caption(payload["question"])

    with st.form("direction"):
        col_a, col_b = st.columns(2)
        with col_a:
            tone = st.selectbox("Tone", payload["suggested_tones"])
            emphasise = st.text_input(
                "Emphasise (comma-separated)",
                placeholder="the ranking model, the SQL depth",
            )
        with col_b:
            avoid = st.text_input(
                "Avoid mentioning (comma-separated)", placeholder="the career break"
            )
            skip_tailoring = st.checkbox("Skip resume tailoring", value=False)
        extra = st.text_area(
            "Anything else the writer should know",
            placeholder="I'm relocating to Berlin in March.",
            height=80,
        )

        go, stop = st.columns(2)
        proceed = go.form_submit_button(
            "Write the application material", type="primary", use_container_width=True
        )
        decline = stop.form_submit_button(
            "Don't write it — just show the gap plan", use_container_width=True
        )

    if proceed or decline:
        direction = {
            "approved": bool(proceed),
            "tone": tone,
            "emphasise": [s.strip() for s in emphasise.split(",") if s.strip()],
            "avoid": [s.strip() for s in avoid.split(",") if s.strip()],
            "extra_context": extra.strip(),
            "skip_resume_tailoring": skip_tailoring,
        }
        config = make_config(st.session_state.thread_id)
        with st.status("Writing and critiquing...", expanded=True) as status:
            _consume(Command(resume=direction), config, status)
            status.update(label="Done", state="complete")
        st.rerun()


# --------------------------------------------------------------------------- #
# Phase 3: results
# --------------------------------------------------------------------------- #
if st.session_state.phase == "done" and st.session_state.result:
    result = st.session_state.result

    if result.get("status") == "failed":
        for err in result.get("errors", []):
            st.error(err["error"])
        st.button("Try again", on_click=_reset)
        st.stop()

    report = result.get("fit_report")
    spec = result.get("job_spec")

    if spec:
        st.subheader(f"{spec.title} — {spec.company}")

    if report:
        label, colour = VERDICT_STYLE[report.verdict]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Fit score", f"{report.fit_score:.0f}%")
        c2.metric("Must-have coverage", f"{report.must_have_coverage:.0f}%")
        c3.metric("Nice-to-have", f"{report.nice_to_have_coverage:.0f}%")
        c4.markdown(
            f"**Verdict**\n\n<span style='color:{colour};font-size:1.6rem;"
            f"font-weight:600'>{label}</span>",
            unsafe_allow_html=True,
        )

    tabs = st.tabs(
        ["Evidence", "Gap plan", "Cover letter", "Tailored resume", "Audit trail"]
    )

    # --- Evidence ---------------------------------------------------------- #
    with tabs[0]:
        assessments = result.get("assessments", [])
        if not assessments:
            st.info("No assessments were produced.")
        for a in sorted(assessments, key=lambda x: (x.strength != "strong", x.requirement_id)):
            icon = {"strong": "✅", "partial": "🟡", "none": "❌"}[str(a.strength)]
            tag = "must-have" if str(a.criticality) == "must_have" else "nice-to-have"
            with st.expander(
                f"{icon} {a.requirement_text or a.requirement_id}  ·  {tag}  ·  "
                f"confidence {a.confidence:.0%}"
            ):
                if a.evidence:
                    st.markdown(f"> {a.evidence}")
                else:
                    st.caption("No supporting evidence found in the resume.")
                if a.reasoning:
                    st.caption(a.reasoning)

    # --- Gap plan ---------------------------------------------------------- #
    with tabs[1]:
        gaps = result.get("gap_analysis")
        if gaps is None:
            st.info("No gap analysis was needed for this role.")
        else:
            st.markdown(f"**Recommendation:** {gaps.recommended_verdict.value.replace('_', ' ')}")
            if gaps.overall_assessment:
                st.write(gaps.overall_assessment)
            for remedy in gaps.remedies:
                with st.expander(f"{remedy.gap}  ·  {remedy.criticality.value.replace('_', '-')}"):
                    st.markdown(f"**Two-week action** — {remedy.two_week_action}")
                    if remedy.reframing:
                        st.markdown(f"**How to frame what you have** — {remedy.reframing}")

    # --- Cover letter ------------------------------------------------------ #
    with tabs[2]:
        letter = result.get("cover_letter")
        critique = result.get("critique")
        if not letter:
            st.info("No cover letter was generated for this run.")
        else:
            if critique:
                cols = st.columns(len(critique.dimensions) + 1)
                cols[0].metric("Critic score", f"{critique.overall_score:.1f}/10")
                for col, dim in zip(cols[1:], critique.dimensions, strict=False):
                    col.metric(dim.name.title(), f"{dim.score:.0f}")
                st.caption(
                    f"Revisions: {result.get('revision_count', 0)}  ·  "
                    f"{'approved' if critique.approved else 'shipped at the revision cap'}"
                )
            st.text_area("Letter", letter, height=380, label_visibility="collapsed")
            st.download_button(
                "Download as .txt",
                letter,
                file_name="cover_letter.txt",
                mime="text/plain",
            )

    # --- Tailored resume --------------------------------------------------- #
    with tabs[3]:
        tailored = result.get("tailored_resume")
        if tailored is None:
            st.info("Resume tailoring was not run for this application.")
        else:
            if tailored.headline:
                st.markdown(f"**Suggested headline** — {tailored.headline}")
            if tailored.summary:
                st.write(tailored.summary)
            for bullet in tailored.rewritten_bullets:
                st.markdown(f"- {bullet.rewritten}")
                if bullet.original:
                    st.caption(f"was: {bullet.original}")
            if tailored.keywords_for_ats:
                st.markdown("**ATS keywords** — " + ", ".join(tailored.keywords_for_ats))

    # --- Audit trail ------------------------------------------------------- #
    with tabs[4]:
        st.caption("Every superstep the graph took, in order.")
        for line in result.get("trace", []):
            st.text(line)
        if result.get("errors"):
            st.subheader("Recovered errors")
            for err in result["errors"]:
                st.warning(f"`{err['node']}` — {err['error']}")

    st.divider()
    st.button("Analyse another role", on_click=_reset, type="primary")
