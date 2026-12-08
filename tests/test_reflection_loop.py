"""The writer/critic cycle must always terminate."""

from __future__ import annotations

import pytest

from job_agent.agents.critic import should_revise
from job_agent.config import get_settings
from job_agent.schemas import Critique
from job_agent.state import JobAppState


def test_approved_draft_exits_the_loop():
    state = JobAppState(critique=Critique(overall_score=9.0, approved=True), revision_count=1)
    assert should_revise(state) == "finalize"


def test_rejected_draft_loops_back_to_the_writer():
    state = JobAppState(critique=Critique(overall_score=4.0, approved=False), revision_count=1)
    assert should_revise(state) == "cover_letter_writer"


def test_revision_cap_forces_an_exit():
    """Without this, a critic that never approves bills forever."""
    cap = get_settings().max_revision_cycles
    state = JobAppState(
        critique=Critique(overall_score=1.0, approved=False), revision_count=cap
    )
    assert should_revise(state) == "finalize"


@pytest.mark.parametrize("revisions", range(0, 6))
def test_loop_terminates_from_any_revision_count(revisions):
    state = JobAppState(
        critique=Critique(overall_score=0.0, approved=False), revision_count=revisions
    )
    assert should_revise(state) in {"cover_letter_writer", "finalize"}


def test_missing_critique_does_not_hang():
    assert should_revise(JobAppState()) == "finalize"
