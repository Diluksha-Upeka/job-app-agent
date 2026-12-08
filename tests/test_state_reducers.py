"""The fan-in reducers are what make concurrent `Send()` writes safe."""

from __future__ import annotations

from job_agent.schemas import EvidenceStrength, RequirementAssessment
from job_agent.state import keep_last, merge_assessments


def _a(rid: str, strength: EvidenceStrength = EvidenceStrength.STRONG) -> RequirementAssessment:
    return RequirementAssessment(requirement_id=rid, strength=strength)


def test_merge_combines_disjoint_branches():
    merged = merge_assessments([_a("a")], [_a("b")])
    assert {m.requirement_id for m in merged} == {"a", "b"}


def test_merge_is_idempotent_on_replay():
    """A superstep replayed from a checkpoint must not duplicate entries."""
    first = merge_assessments([], [_a("a"), _a("b")])
    replayed = merge_assessments(first, [_a("a"), _a("b")])
    assert len(replayed) == 2


def test_merge_last_write_wins_per_requirement():
    merged = merge_assessments(
        [_a("a", EvidenceStrength.NONE)], [_a("a", EvidenceStrength.STRONG)]
    )
    assert len(merged) == 1
    assert merged[0].strength is EvidenceStrength.STRONG


def test_keep_last_never_clobbers_with_none():
    assert keep_last("value", None) == "value"
    assert keep_last("value", "newer") == "newer"
