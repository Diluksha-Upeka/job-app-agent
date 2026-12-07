"""Command-line entry point.

Useful for batch runs and for smoke-testing the graph against the real API
without starting a server. `--auto` disables the human-review interrupt so the
whole pipeline runs unattended.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from pathlib import Path

from langgraph.types import Command

from job_agent.config import get_settings
from job_agent.observability import configure_logging
from job_agent.runtime import get_graph, make_config, new_thread_id, start_state
from job_agent.tools.resume_io import ResumeReadError, extract_resume_text


def _force_utf8_stdout() -> None:
    """Make stdout tolerate model output on a legacy Windows code page.

    Models routinely emit en dashes and non-breaking hyphens. On a cp1252
    console that raises UnicodeEncodeError *after* the run has completed and
    been billed, which is the worst possible moment to lose the output.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(ValueError, OSError):
                reconfigure(encoding="utf-8", errors="replace")


def _read_source(value: str) -> str:
    """Treat an existing path as a file, anything else as literal text."""
    path = Path(value)
    try:
        if path.is_file():
            if path.suffix.lower() == ".pdf":
                return extract_resume_text(
                    file_bytes=path.read_bytes(), filename=path.name
                )
            return path.read_text(encoding="utf-8")
    except OSError:
        pass
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="job-agent",
        description="Analyse a job posting against a resume.",
    )
    parser.add_argument("--job", required=True, help="Posting URL, text, or a file path.")
    parser.add_argument("--resume", required=True, help="Resume text or a .pdf/.txt path.")
    parser.add_argument("--user-id", default="cli")
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Skip the human-review interrupt and run unattended.",
    )
    parser.add_argument("--tone", default="professional")
    parser.add_argument("--json", action="store_true", help="Emit the result as JSON.")
    parser.add_argument("--graph", action="store_true", help="Print the topology and exit.")
    args = parser.parse_args(argv)

    _force_utf8_stdout()
    configure_logging()

    if args.graph:
        print(get_graph().get_graph().draw_mermaid())
        return 0

    try:
        resume_text = _read_source(args.resume)
        if len(resume_text.strip()) < 120:
            raise ResumeReadError("Resume is too short; pass the full text or a file.")
    except ResumeReadError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    settings = get_settings()
    graph = get_graph()
    thread_id = new_thread_id()
    config = make_config(thread_id, user_id=args.user_id)

    state = graph.invoke(start_state(_read_source(args.job), resume_text), config)

    # Answer the interrupt non-interactively when --auto was passed.
    if "__interrupt__" in state and args.auto:
        state = graph.invoke(
            Command(resume={"approved": True, "tone": args.tone}), config
        )
    elif "__interrupt__" in state:
        payload = state["__interrupt__"][0].value
        print(json.dumps({"awaiting_human": payload, "thread_id": thread_id}, indent=2))
        print(
            "\nRe-run with --auto to proceed automatically, or resume this "
            f"thread via the API: POST /runs/{thread_id}/resume",
            file=sys.stderr,
        )
        return 0

    report = state.get("fit_report")

    if args.json:
        print(
            json.dumps(
                {
                    "thread_id": thread_id,
                    "status": state.get("status"),
                    "fit_report": report.model_dump(mode="json") if report else None,
                    "cover_letter": state.get("cover_letter"),
                    "trace": state.get("trace", []),
                    "errors": state.get("errors", []),
                },
                indent=2,
            )
        )
        return 0

    if state.get("status") == "failed":
        for err in state.get("errors", []):
            print(f"error: {err['error']}", file=sys.stderr)
        return 1

    spec = state.get("job_spec")
    if spec:
        print(f"\n{spec.title} at {spec.company}")
    if report:
        print(
            f"Fit {report.fit_score:.0f}%  "
            f"(must-haves {report.must_have_coverage:.0f}%)  "
            f"-> {report.verdict.value.replace('_', ' ')}"
        )
        if report.blocking_gaps:
            print("\nUnmet must-haves:")
            for gap in report.blocking_gaps:
                print(f"  - {gap}")

    if gaps := state.get("gap_analysis"):
        print("\nGap plan:")
        for remedy in gaps.remedies:
            print(f"  - {remedy.gap}\n      do: {remedy.two_week_action}")

    if letter := state.get("cover_letter"):
        critique = state.get("critique")
        suffix = f" (critic {critique.overall_score:.1f}/10)" if critique else ""
        print(f"\n--- Cover letter{suffix} ---\n{letter}")

    print(f"\nthread: {thread_id}  ·  checkpoints: {settings.checkpoint_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
