"""End-to-end graph behaviour, offline.

These are the tests that prove the multi-agent machinery works: the parallel
fan-out, the dynamic `Send()` map-reduce, the `interrupt()`/resume cycle, and
the reflection loop.
"""

from __future__ import annotations

import threading

import httpx
import pytest
from langgraph.cache.memory import InMemoryCache
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from job_agent.graphs import build_graph
from job_agent.schemas import HumanDirection, NextStep
from job_agent.serde import build_serializer
from job_agent.state import initial_state


@pytest.fixture
def graph():
    """A graph with its own in-memory persistence per test.

    Uses the same hardened serializer as production, so a type that would be
    refused from a real checkpoint is refused here too.
    """
    return build_graph(
        checkpointer=InMemorySaver(serde=build_serializer()),
        store=InMemoryStore(),
        cache=InMemoryCache(),
    )


@pytest.fixture
def config():
    return {
        "configurable": {"thread_id": "t-test", "user_id": "u-test"},
        "recursion_limit": 40,
    }


def _start(job_text, resume_text):
    return dict(initial_state(job_text, resume_text, "run-test"))


# --------------------------------------------------------------------------- #
# Input validation
# --------------------------------------------------------------------------- #
def test_short_resume_fails_before_any_llm_call(graph, config, fake_llm, job_text):
    result = graph.invoke(_start(job_text, "too short"), config)
    assert result["status"] == "failed"
    assert "too short" in result["errors"][0]["error"].lower()
    assert fake_llm.calls == []  # no tokens spent on invalid input


def test_unreachable_url_fails_gracefully(graph, config, fake_llm, resume_text, monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(httpx.Client, "get", boom)
    result = graph.invoke(_start("https://jobs.example.com/x", resume_text), config)
    assert result["status"] == "failed"
    assert "paste" in result["errors"][0]["error"].lower()
    assert fake_llm.calls == []


# --------------------------------------------------------------------------- #
# Parallel fan-out and Send() map-reduce
# --------------------------------------------------------------------------- #
def test_both_parsers_run(graph, config, fake_llm, job_text, resume_text):
    graph.invoke(_start(job_text, resume_text), config)
    assert fake_llm.count("JobSpec") == 1
    assert fake_llm.count("CandidateProfile") == 1


def test_parsers_run_concurrently(graph, config, fake_llm, job_text, resume_text):
    """Prove real concurrency with a barrier rather than trusting stream shape.

    Each parser blocks on a 2-party barrier. If the two nodes run in the same
    superstep both reach it and it releases; if LangGraph serialised them the
    first would wait alone and time out. This is a positive proof of
    overlapping execution, which a count of streamed chunks is not.
    """
    barrier = threading.Barrier(2, timeout=5.0)
    reached: list[str] = []

    def _gate(name, build):
        def factory(_ctx):
            try:
                barrier.wait()
                reached.append(name)
            except threading.BrokenBarrierError:
                pass
            return build()

        return factory

    from conftest import _default_job_spec, _default_profile
    from job_agent.schemas import CandidateProfile, JobSpec

    fake_llm.registry[JobSpec] = _gate("jd", _default_job_spec)
    fake_llm.registry[CandidateProfile] = _gate("resume", _default_profile)

    graph.invoke(_start(job_text, resume_text), config)
    assert sorted(reached) == ["jd", "resume"], (
        "parsers did not overlap -- the fan-out was serialised"
    )


def test_one_scorer_runs_per_requirement(graph, config, fake_llm, job_text, resume_text, job_spec):
    """Fan-out width is decided at runtime from the parsed posting."""
    graph.invoke(_start(job_text, resume_text), config)
    assert fake_llm.count("RequirementAssessment") == len(job_spec.requirements)


def test_cap_bounds_each_wave_but_scores_everything(
    graph, config, fake_llm, job_text, resume_text, monkeypatch, job_spec
):
    """`max_concurrent_scorers` is a concurrency limit, not a budget.

    With a cap of 2 and 6 requirements the graph must take 3 scoring waves and
    still assess all 6. Dropping the surplus would report a fit score computed
    from an arbitrary subset of the posting.
    """
    monkeypatch.setattr(
        "job_agent.agents.requirement_scorer.get_settings",
        lambda: _settings_with(max_concurrent_scorers=2),
    )
    fake_llm.routing_override = NextStep.ADVISE
    result = graph.invoke(_start(job_text, resume_text), config)

    n = len(job_spec.requirements)
    assert fake_llm.count("RequirementAssessment") == n
    assert {a.requirement_id for a in result["assessments"]} == {
        r.id for r in job_spec.requirements
    }
    assert result["scoring_waves"] == 3  # ceil(6 / 2)


def test_must_haves_are_scored_in_the_first_wave(
    graph, config, fake_llm, job_text, resume_text, monkeypatch, job_spec
):
    """If the wave cap ever truncates, must-haves must not be what is deferred."""
    monkeypatch.setattr(
        "job_agent.agents.requirement_scorer.get_settings",
        lambda: _settings_with(max_concurrent_scorers=4),
    )
    fake_llm.routing_override = NextStep.ADVISE

    first_wave: list[str] = []
    for mode, chunk in graph.stream(
        _start(job_text, resume_text), config, stream_mode=["updates"]
    ):
        if mode == "updates" and "score_requirement" in chunk:
            update = chunk["score_requirement"]
            updates = update if isinstance(update, list) else [update]
            for u in updates:
                first_wave += [a.requirement_id for a in u.get("assessments", [])]
            if first_wave:
                break

    must_have_ids = {r.id for r in job_spec.must_haves}
    assert set(first_wave) <= must_have_ids or must_have_ids <= set(first_wave)


def test_reduce_step_sees_every_assessment(graph, config, fake_llm, job_text, resume_text, job_spec):
    result = graph.invoke(_start(job_text, resume_text), config)
    assert len(result["assessments"]) == len(job_spec.requirements)
    assert result["fit_report"] is not None


def test_a_failing_scorer_does_not_fail_the_run(
    graph, config, fake_llm, job_text, resume_text
):
    """One bad worker degrades to an explicit `none` and is recorded.

    The alternative -- letting the exception escape -- would throw away the
    other five assessments and the whole run with them.
    """
    from job_agent.schemas import EvidenceStrength, RequirementAssessment

    calls = {"n": 0}

    def flaky(ctx):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("provider exploded")
        return fake_llm._assessment(ctx)

    fake_llm.registry[RequirementAssessment] = flaky

    result = graph.invoke(_start(job_text, resume_text), config)

    # Still produced a usable report from the surviving workers.
    assert result["fit_report"] is not None
    assert len(result["assessments"]) == 6
    # The failure is surfaced, not swallowed.
    assert any("provider exploded" in e["error"] for e in result["errors"])
    degraded = [
        a for a in result["assessments"] if a.reasoning.startswith("Scoring failed")
    ]
    assert len(degraded) == 1
    assert degraded[0].strength is EvidenceStrength.NONE
    assert degraded[0].confidence == 0.0


def _settings_with(**overrides):
    from job_agent.config import get_settings

    return get_settings().model_copy(update=overrides)


# --------------------------------------------------------------------------- #
# Human-in-the-loop
# --------------------------------------------------------------------------- #
def test_graph_interrupts_for_human_direction(
    graph, config, fake_llm, job_text, resume_text
):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    result = graph.invoke(_start(job_text, resume_text), config)

    assert "__interrupt__" in result
    payload = result["__interrupt__"][0].value
    assert payload["kind"] == "pre_write_direction"
    assert payload["fit_report"]["fit_score"] > 0
    # The human is shown real, computed context -- not a blank form.
    assert "Kubernetes" in " ".join(payload["blocking_gaps"])
    assert result.get("cover_letter") is None


def test_resume_after_interrupt_completes_the_run(
    graph, config, fake_llm, job_text, resume_text
):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    graph.invoke(_start(job_text, resume_text), config)

    direction = HumanDirection(approved=True, tone="direct", emphasise=["PyTorch"])
    final = graph.invoke(
        Command(resume=direction.model_dump(mode="json")), config
    )

    assert final["status"] == "complete"
    assert final["cover_letter"]
    assert final["human_direction"].tone == "direct"


def test_state_survives_a_fresh_graph_object(
    config, fake_llm, job_text, resume_text
):
    """The whole point of checkpointing: the process can go away mid-run."""
    saver, store = InMemorySaver(serde=build_serializer()), InMemoryStore()
    first = build_graph(checkpointer=saver, store=store, cache=InMemoryCache())
    fake_llm.routing_override = NextStep.WRITE_LETTER
    first.invoke(_start(job_text, resume_text), config)

    # A different compiled graph, sharing only the persistence layer.
    second = build_graph(checkpointer=saver, store=store, cache=InMemoryCache())
    snapshot = second.get_state(config)
    assert snapshot.next, "run should be suspended, not finished"

    final = second.invoke(Command(resume={"approved": True, "tone": "warm"}), config)
    assert final["status"] == "complete"
    assert final["cover_letter"]


def test_human_rejection_skips_generation(graph, config, fake_llm, job_text, resume_text):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    graph.invoke(_start(job_text, resume_text), config)
    final = graph.invoke(Command(resume={"approved": False}), config)

    assert final["status"] == "complete"
    assert not final.get("cover_letter")


def test_free_text_resume_payload_is_tolerated(graph, config, fake_llm, job_text, resume_text):
    """The resume value crosses an HTTP boundary; accept a bare string."""
    fake_llm.routing_override = NextStep.WRITE_LETTER
    graph.invoke(_start(job_text, resume_text), config)
    final = graph.invoke(Command(resume="keep it short and technical"), config)
    assert final["status"] == "complete"
    assert final["human_direction"].extra_context == "keep it short and technical"


# --------------------------------------------------------------------------- #
# Routing branches
# --------------------------------------------------------------------------- #
def test_weak_fit_produces_a_gap_plan_not_a_letter(
    graph, config, fake_llm, job_text, resume_text
):
    """The honest answer to 'should I apply?' is sometimes no."""
    fake_llm.routing_override = NextStep.ADVISE
    result = graph.invoke(_start(job_text, resume_text), config)

    # Kubernetes is an unmet must-have, so the supervisor routes to the advisor.
    assert result.get("gap_analysis") is not None
    assert result["gap_analysis"].remedies
    assert "advisor" in result["visited"]


def test_tailoring_subgraph_filters_fabricated_bullets(
    graph, config, fake_llm, job_text, resume_text
):
    fake_llm.routing_override = NextStep.TAILOR_RESUME
    result = graph.invoke(_start(job_text, resume_text), config)
    tailored = result.get("tailored_resume")
    assert tailored is not None
    # The fake generator emits one good bullet and one with an invented "47 clusters".
    assert all("47" not in b.rewritten for b in tailored.rewritten_bullets)


# --------------------------------------------------------------------------- #
# Reflection loop
# --------------------------------------------------------------------------- #
def test_rejected_draft_is_revised(graph, config, fake_llm, job_text, resume_text):
    fake_llm.routing_override = NextStep.WRITE_LETTER
    fake_llm.critique_scores = [5.0, 9.4]  # reject once, then approve

    graph.invoke(_start(job_text, resume_text), config)
    final = graph.invoke(Command(resume={"approved": True}), config)

    assert final["revision_count"] == 2
    assert fake_llm.count("Critique") == 2
    assert [h["triggered_by"] for h in final["revision_history"]] == [
        "first_draft",
        "critique",
    ]
    assert final["critique"].approved


def test_revision_cap_is_enforced_end_to_end(graph, config, fake_llm, job_text, resume_text):
    """A critic that never approves must not bill forever."""
    fake_llm.routing_override = NextStep.WRITE_LETTER
    fake_llm.critique_scores = [2.0] * 10  # always reject

    graph.invoke(_start(job_text, resume_text), config)
    final = graph.invoke(Command(resume={"approved": True}), config)

    from job_agent.config import get_settings

    assert final["status"] == "complete"
    assert final["revision_count"] <= get_settings().max_revision_cycles + 1
    assert final["cover_letter"], "the best available draft should still ship"


# --------------------------------------------------------------------------- #
# Observability surface
# --------------------------------------------------------------------------- #
def test_run_produces_an_audit_trail(graph, config, fake_llm, job_text, resume_text):
    result = graph.invoke(_start(job_text, resume_text), config)
    assert result["trace"]
    assert any("supervisor" in line for line in result["trace"])
    assert any("fit_scorer" in line for line in result["trace"])


def test_progress_events_are_streamed(graph, config, fake_llm, job_text, resume_text):
    events = [
        chunk
        for mode, chunk in graph.stream(
            _start(job_text, resume_text), config, stream_mode=["custom"]
        )
        if mode == "custom"
    ]
    phases = {e["phase"] for e in events}
    assert {"intake", "parsing", "scoring", "aggregating"} <= phases
    assert all("message" in e for e in events)
