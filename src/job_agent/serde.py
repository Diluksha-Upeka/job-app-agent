"""Checkpoint serialization, locked down to this project's own types.

LangGraph's default serializer deserializes arbitrary Python types from the
checkpoint database and only warns about it. Its own docstring is explicit
that this is a code-execution risk if anything can write to that database.
Since `JobAppState` carries Pydantic models, the state genuinely needs custom
types -- so rather than leaving the door open, we enumerate exactly which ones
are allowed and let the serializer reject the rest.

This also silences the "Deserializing unregistered type" warnings, which
LangGraph says it will turn into hard errors in a future release.
"""

from __future__ import annotations

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from job_agent import schemas

# Every custom type that can legitimately appear inside JobAppState.
ALLOWED_TYPES: tuple[type, ...] = (
    schemas.Criticality,
    schemas.EvidenceStrength,
    schemas.Verdict,
    schemas.NextStep,
    schemas.Requirement,
    schemas.JobSpec,
    schemas.ExperienceItem,
    schemas.CandidateProfile,
    schemas.RequirementAssessment,
    schemas.FitReport,
    schemas.RoutingDecision,
    schemas.GapRemedy,
    schemas.GapAnalysis,
    schemas.CoverLetter,
    schemas.CritiqueDimension,
    schemas.Critique,
    schemas.ResumeBullet,
    schemas.TailoredResume,
    schemas.HumanReviewRequest,
    schemas.HumanDirection,
)


def build_serializer() -> JsonPlusSerializer:
    """A serializer restricted to built-in safe types plus `ALLOWED_TYPES`.

    Passing an explicit allowlist (rather than `True`) opts out of the
    permissive default, so an unexpected type in a checkpoint is refused
    instead of being silently reconstructed.
    """
    return JsonPlusSerializer(
        allowed_msgpack_modules=[
            (t.__module__, t.__qualname__) for t in ALLOWED_TYPES
        ]
    )
