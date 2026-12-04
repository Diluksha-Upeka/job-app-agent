"""Intake node: normalise raw input before the parallel parsing fan-out.

Kept deliberately LLM-free. Network I/O and validation happen here so that a
bad URL fails once, cheaply, with an actionable message -- before any tokens
are spent.
"""

from __future__ import annotations

from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.state import JobAppState
from job_agent.tools.jd_fetch import JobFetchError, fetch_job_text

log = get_logger(__name__)

NODE = "intake"


def intake(state: JobAppState) -> dict:
    with node_span(NODE, log):
        emit("intake", "Reading job posting...")
        job_input = (state.get("job_input") or "").strip()
        resume_text = (state.get("resume_text") or "").strip()

        if not job_input:
            return {
                "status": "failed",
                "errors": [{"node": NODE, "error": "No job description provided."}],
                "visited": [NODE],
            }
        if len(resume_text) < 120:
            return {
                "status": "failed",
                "errors": [
                    {
                        "node": NODE,
                        "error": "Resume text is too short to analyse. Paste the full resume.",
                    }
                ],
                "visited": [NODE],
            }

        try:
            result = fetch_job_text(job_input)
        except JobFetchError as exc:
            # A fetch failure is a user-fixable condition, not a crash.
            return {
                "status": "failed",
                "errors": [{"node": NODE, "error": str(exc)}],
                "visited": [NODE],
            }

        emit(
            "intake",
            f"Job posting ready ({len(result.text):,} chars via {result.method}).",
            method=result.method,
        )
        return {
            "raw_job_text": result.text,
            "job_source_url": result.source_url,
            "resume_text": resume_text,
            "trace": [f"{NODE}: loaded posting via {result.method}"],
            "visited": [NODE],
        }
