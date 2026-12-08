"""CLI entry point."""

from __future__ import annotations

import json

import pytest

from job_agent import cli
from job_agent.schemas import NextStep


@pytest.fixture
def cli_graph(fake_llm, monkeypatch):
    """Point the CLI at an isolated in-memory graph."""
    from langgraph.cache.memory import InMemoryCache
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.store.memory import InMemoryStore

    from job_agent.graphs import build_graph
    from job_agent.serde import build_serializer

    graph = build_graph(
        checkpointer=InMemorySaver(serde=build_serializer()),
        store=InMemoryStore(),
        cache=InMemoryCache(),
    )
    monkeypatch.setattr(cli, "get_graph", lambda: graph)
    return graph


def test_graph_flag_prints_the_topology(cli_graph, capsys):
    assert cli.main(["--job", "x", "--resume", "y", "--graph"]) == 0
    assert "supervisor" in capsys.readouterr().out


def test_short_resume_exits_with_an_error(cli_graph, capsys):
    assert cli.main(["--job", "a job", "--resume", "tiny"]) == 2
    assert "too short" in capsys.readouterr().err


def test_auto_mode_runs_end_to_end(cli_graph, fake_llm, job_text, resume_text, capsys):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    assert cli.main(["--job", job_text, "--resume", resume_text, "--auto"]) == 0
    out = capsys.readouterr().out
    assert "Fit " in out
    assert "Cover letter" in out


def test_json_output_is_machine_readable(cli_graph, fake_llm, job_text, resume_text, capsys):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    assert cli.main(["--job", job_text, "--resume", resume_text, "--auto", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "complete"
    assert payload["fit_report"]["fit_score"] > 0
    assert payload["cover_letter"]


def test_without_auto_it_reports_the_pending_interrupt(
    cli_graph, fake_llm, job_text, resume_text, capsys
):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    assert cli.main(["--job", job_text, "--resume", resume_text]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["awaiting_human"]["kind"] == "pre_write_direction"
    assert payload["thread_id"]


def test_file_paths_are_read(cli_graph, fake_llm, tmp_path, job_text, resume_text, capsys):
    job_file = tmp_path / "job.txt"
    resume_file = tmp_path / "cv.txt"
    job_file.write_text(job_text, encoding="utf-8")
    resume_file.write_text(resume_text, encoding="utf-8")

    fake_llm.routing_override = NextStep.ADVISE
    assert cli.main(["--job", str(job_file), "--resume", str(resume_file), "--auto"]) == 0
    assert "Nimbus Analytics" in capsys.readouterr().out
