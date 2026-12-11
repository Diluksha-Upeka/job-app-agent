"""Streamlit front end.

Consumes the graph's `custom` progress stream directly (no HTTP hop) and
drives the human-in-the-loop interrupt with a form. `thread_id` is held in
session state, which is what makes the two-phase run -- analyse, then
review-and-write -- work across reruns. All visuals live in `ui/`.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent / "src"))

from langgraph.types import Command
from ui import components as ui
from ui.theme import CSS

from job_agent.config import get_settings
from job_agent.runtime import get_graph, make_config, new_thread_id, start_state
from job_agent.tools.resume_io import ResumeReadError, extract_resume_text

st.set_page_config(page_title="Job Agent", page_icon="◆", layout="wide")
st.html(CSS)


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
    st.html(ui.error(
        "Configuration error. Copy .env.example to .env and set a real GROQ_API_KEY.\n\n"
        f"{exc}"
    ))
    st.stop()


# --------------------------------------------------------------------------- #
# Run helpers
# --------------------------------------------------------------------------- #
def _consume(payload, config, slot) -> None:
    """Stream one leg of the run, redrawing the pipeline on every event."""
    graph = _graph()
    events: list[dict] = []
    interrupt = None
    started = time.monotonic()
    slot.html(ui.pipeline(events, running=True))

    for mode, chunk in graph.stream(payload, config, stream_mode=["custom", "updates"]):
        if mode == "custom":
            events.append({**chunk, "t": time.monotonic() - started})
            slot.html(ui.pipeline(events, running=True))
        elif mode == "updates" and "__interrupt__" in chunk:
            interrupts = chunk["__interrupt__"]
            interrupt = interrupts[0].value if interrupts else None

    st.session_state.events = events
    st.session_state.result = graph.get_state(config).values

    if interrupt is not None:
        st.session_state.interrupt = interrupt
        st.session_state.phase = "review"
    else:
        st.session_state.interrupt = None
        st.session_state.phase = "done"


def _reset() -> None:
    for key in ("thread_id", "interrupt", "result"):
        st.session_state[key] = None
    st.session_state.events = []
    st.session_state.phase = "input"


def _split(text: str) -> list[str]:
    return [s.strip() for s in text.split(",") if s.strip()]


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.html(ui.sidebar(settings, st.session_state.thread_id))
    st.write("")
    if st.button("New analysis", use_container_width=True):
        _reset()
        st.rerun()
    with st.expander("Graph topology"):
        st.code(_graph().get_graph().draw_mermaid(), language="mermaid")


st.html(ui.hero(st.session_state.thread_id, compact=st.session_state.phase != "input"))


# --------------------------------------------------------------------------- #
# Phase 1: input
# --------------------------------------------------------------------------- #
if st.session_state.phase == "input":
    left, right = st.columns(2, gap="medium")

    with left, st.container(key="panel_job"):
        st.html(ui.label("01", "Job posting",
                         "A URL works for most ATS boards. LinkedIn and Indeed block "
                         "fetching, so paste the text for those."))
        job_input = st.text_area(
            "Job posting",
            height=300,
            placeholder="https://boards.greenhouse.io/…  or paste the full description",
            label_visibility="collapsed",
        )

    with right, st.container(key="panel_resume"):
        st.html(ui.label("02", "Your resume", "PDF, TXT or Markdown. Text-based PDFs only."))
        upload = st.file_uploader(
            "Resume file", type=["pdf", "txt", "md"], label_visibility="collapsed"
        )
        resume_paste = st.text_area(
            "Resume text",
            height=150,
            placeholder="…or paste it here",
            label_visibility="collapsed",
        )

    st.write("")
    run = st.button("Analyse fit  →", type="primary", use_container_width=True)
    slot = st.empty()

    if run:
        try:
            resume_text = extract_resume_text(
                pasted=resume_paste,
                file_bytes=upload.getvalue() if upload else None,
                filename=upload.name if upload else None,
            )
        except ResumeReadError as exc:
            slot.html(ui.error(str(exc)))
            st.stop()

        if not job_input.strip():
            slot.html(ui.error("Add a job posting URL or paste the description."))
            st.stop()

        st.session_state.thread_id = new_thread_id()
        _consume(start_state(job_input, resume_text), make_config(st.session_state.thread_id), slot)
        st.rerun()


# --------------------------------------------------------------------------- #
# Phase 2: human review (the interrupt)
# --------------------------------------------------------------------------- #
if st.session_state.phase == "review" and st.session_state.interrupt:
    payload = st.session_state.interrupt

    st.html(ui.pipeline(st.session_state.events, running=False))
    st.write("")
    st.html(ui.scorecard(payload["fit_report"], payload["job_title"], payload["company"]))
    if payload["blocking_gaps"]:
        st.write("")
        st.html(ui.blocking_gaps(payload["blocking_gaps"]))

    st.write("")
    st.html(ui.label("03", "Your direction", payload["question"]))

    with st.form("direction"):
        col_a, col_b = st.columns(2)
        with col_a:
            tone = st.selectbox("Tone", payload["suggested_tones"])
            emphasise = st.text_input(
                "Emphasise", placeholder="the ranking model, the SQL depth"
            )
        with col_b:
            avoid = st.text_input("Avoid mentioning", placeholder="the career break")
            st.write("")
            skip_tailoring = st.toggle("Skip resume tailoring", value=False)
        extra = st.text_area(
            "Anything else the writer should know",
            placeholder="I'm relocating to Berlin in March.",
            height=80,
        )
        go, stop = st.columns([3, 2])
        proceed = go.form_submit_button(
            "Write the application  →", type="primary", use_container_width=True
        )
        decline = stop.form_submit_button(
            "Just show me the gap plan", use_container_width=True
        )

    slot = st.empty()
    if proceed or decline:
        direction = {
            "approved": bool(proceed),
            "tone": tone,
            "emphasise": _split(emphasise),
            "avoid": _split(avoid),
            "extra_context": extra.strip(),
            "skip_resume_tailoring": skip_tailoring,
        }
        _consume(Command(resume=direction), make_config(st.session_state.thread_id), slot)
        st.rerun()


# --------------------------------------------------------------------------- #
# Phase 3: results
# --------------------------------------------------------------------------- #
if st.session_state.phase == "done" and st.session_state.result:
    result = st.session_state.result

    if result.get("status") == "failed":
        for err in result.get("errors", []):
            st.html(ui.error(err["error"]))
        st.write("")
        st.button("Try again", on_click=_reset, type="primary")
        st.stop()

    report = result.get("fit_report")
    spec = result.get("job_spec")

    if report:
        st.html(ui.scorecard(
            report.model_dump(mode="json"),
            spec.title if spec else "",
            spec.company if spec else "",
        ))
        st.write("")

    tabs = st.tabs(["Evidence", "Gap plan", "Cover letter", "Tailored resume", "Audit trail"])

    with tabs[0]:
        assessments = result.get("assessments", [])
        st.html(ui.evidence(assessments) if assessments else ui.empty("No assessments were produced."))

    with tabs[1]:
        gaps = result.get("gap_analysis")
        st.html(ui.gap_plan(gaps) if gaps else ui.empty("No gap analysis was needed for this role."))

    with tabs[2]:
        letter = result.get("cover_letter")
        critique = result.get("critique")
        if not letter:
            st.html(ui.empty("No cover letter was generated for this run."))
        else:
            main, side = st.columns([5, 2], gap="medium")
            with main:
                st.html(ui.letter(letter))
                st.write("")
                st.download_button(
                    "Download .txt", letter, file_name="cover_letter.txt", mime="text/plain"
                )
            with side:
                if critique:
                    st.html(ui.critic(critique, result.get("revision_count", 0)))

    with tabs[3]:
        tailored = result.get("tailored_resume")
        st.html(ui.tailored(tailored) if tailored else ui.empty("Resume tailoring was not run for this application."))

    with tabs[4]:
        st.html(ui.timeline(result.get("trace", [])))
        for err in result.get("errors", []):
            st.html(ui.error(f"{err['node']}: {err['error']}"))

    st.write("")
    st.button("Analyse another role  →", on_click=_reset, type="primary")
