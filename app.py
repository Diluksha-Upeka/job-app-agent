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

st.set_page_config(
    page_title="Job Agent", page_icon="◆", layout="wide", initial_sidebar_state="collapsed"
)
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
    st.html(ui.error(f"Set GROQ_API_KEY in .env to get started. ({exc})"))
    st.stop()


# --------------------------------------------------------------------------- #
# Run helpers
# --------------------------------------------------------------------------- #
def _consume(payload, config, slot) -> None:
    """Stream one leg of the run, redrawing the progress card on every event."""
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


def _centered_button(label: str, **kwargs) -> bool:
    _, mid, _ = st.columns([1, 1, 1])
    return mid.button(label, use_container_width=True, **kwargs)


# --------------------------------------------------------------------------- #
# Chrome
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.html(ui.sidebar(settings, st.session_state.thread_id))
    if st.button("New analysis", use_container_width=True, key="new_side"):
        _reset()
        st.rerun()
    with st.expander("Graph"):
        st.code(_graph().get_graph().draw_mermaid(), language="mermaid")

st.html(ui.hero(st.session_state.thread_id, compact=st.session_state.phase != "input"))


# --------------------------------------------------------------------------- #
# Phase 1: input
# --------------------------------------------------------------------------- #
if st.session_state.phase == "input":
    stage = st.empty()
    with stage.container():
        left, right = st.columns(2, gap="medium")
        with left, st.container(key="panel_job"):
            st.html(ui.label("1", "Job"))
            job_input = st.text_area(
                "Job",
                height=268,
                placeholder="Paste a job description or a link",
                label_visibility="collapsed",
            )
        with right, st.container(key="panel_resume"):
            st.html(ui.label("2", "Resume"))
            upload = st.file_uploader(
                "Resume file", type=["pdf", "txt", "md"], label_visibility="collapsed"
            )
            resume_paste = st.text_area(
                "Resume",
                height=140,
                placeholder="Or paste it",
                label_visibility="collapsed",
            )
        st.write("")
        run = _centered_button("Analyse", type="primary")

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
            slot.html(ui.error("Add a job posting first."))
            st.stop()

        stage.empty()
        st.session_state.thread_id = new_thread_id()
        _consume(start_state(job_input, resume_text), make_config(st.session_state.thread_id), slot)
        st.rerun()


# --------------------------------------------------------------------------- #
# Phase 2: human review (the interrupt)
# --------------------------------------------------------------------------- #
if st.session_state.phase == "review" and st.session_state.interrupt:
    payload = st.session_state.interrupt
    tones = payload["suggested_tones"]

    stage = st.empty()
    with stage.container():
        st.html(ui.scorecard(payload["fit_report"], payload["job_title"], payload["company"]))
        if payload["blocking_gaps"]:
            st.write("")
            st.html(ui.blocking_gaps(payload["blocking_gaps"]))
        st.write("")

        with st.form("direction", border=False):
            st.html(ui.label("3", "How should it sound?"))
            tone = st.segmented_control(
                "Tone", tones, default=tones[0], label_visibility="collapsed"
            )
            col_a, col_b = st.columns(2)
            emphasise = col_a.text_input("Highlight", placeholder="the ranking model, SQL")
            avoid = col_b.text_input("Leave out", placeholder="the career break")
            with st.expander("More"):
                extra = st.text_area(
                    "Note to the writer",
                    placeholder="I'm relocating to Berlin in March.",
                    height=80,
                )
                tailor = st.toggle("Tailor my resume", value=True)
            st.write("")
            go, stop = st.columns([3, 2])
            proceed = go.form_submit_button("Write it", type="primary", use_container_width=True)
            decline = stop.form_submit_button("Gap plan only", use_container_width=True)

    slot = st.empty()
    if proceed or decline:
        direction = {
            "approved": bool(proceed),
            "tone": tone or tones[0],
            "emphasise": _split(emphasise),
            "avoid": _split(avoid),
            "extra_context": extra.strip(),
            "skip_resume_tailoring": not tailor,
        }
        stage.empty()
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
        _centered_button("Try again", type="primary", on_click=_reset)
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

    tabs = st.tabs(["Evidence", "Gaps", "Letter", "Resume", "Trace"])

    with tabs[0]:
        assessments = result.get("assessments", [])
        st.html(ui.evidence(assessments) if assessments else ui.empty("No assessments."))

    with tabs[1]:
        gaps = result.get("gap_analysis")
        st.html(ui.gap_plan(gaps) if gaps else ui.empty("No gaps worth planning for."))

    with tabs[2]:
        letter = result.get("cover_letter")
        critique = result.get("critique")
        if not letter:
            st.html(ui.empty("No letter for this run."))
        else:
            main, side = st.columns([5, 2], gap="medium")
            with main:
                st.html(ui.letter(letter))
                st.write("")
                st.download_button(
                    "Download", letter, file_name="cover_letter.txt", mime="text/plain"
                )
            with side:
                if critique:
                    st.html(ui.critic(critique, result.get("revision_count", 0)))

    with tabs[3]:
        tailored = result.get("tailored_resume")
        st.html(ui.tailored(tailored) if tailored else ui.empty("Resume tailoring was skipped."))

    with tabs[4]:
        st.html(ui.timeline(result.get("trace", [])))
        for err in result.get("errors", []):
            st.html(ui.error(f"{err['node']}: {err['error']}"))

    st.write("")
    st.write("")
    _centered_button("New analysis", on_click=_reset, key="new_bottom")
