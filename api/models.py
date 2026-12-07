"""Request/response contracts for the HTTP API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from job_agent.schemas import (
    CandidateProfile,
    Critique,
    FitReport,
    GapAnalysis,
    JobSpec,
    TailoredResume,
)


class AnalyzeRequest(BaseModel):
    job_input: str = Field(
        ...,
        min_length=1,
        description="A job posting URL, or the full job description text.",
    )
    resume_text: str = Field(..., min_length=120, description="Resume text.")
    user_id: str = Field(default="anonymous", max_length=128)
    thread_id: str | None = Field(
        default=None,
        description="Supply to resume or re-run an existing thread; omit to start fresh.",
    )

    @field_validator("job_input", "resume_text")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class ResumeRequest(BaseModel):
    """The human's answer to a `pre_write_direction` interrupt."""

    approved: bool = True
    tone: str = Field(default="professional", max_length=64)
    emphasise: list[str] = Field(default_factory=list, max_length=10)
    avoid: list[str] = Field(default_factory=list, max_length=10)
    extra_context: str = Field(default="", max_length=2000)
    skip_resume_tailoring: bool = False
    user_id: str = Field(
        default="anonymous",
        max_length=128,
        description="Carried through to the long-term memory namespace; the "
        "checkpoint's config does not preserve it.",
    )


class RunSummary(BaseModel):
    thread_id: str
    run_id: str | None = None
    status: str
    awaiting_human: bool = False
    interrupt: dict[str, Any] | None = None
    job_spec: JobSpec | None = None
    candidate: CandidateProfile | None = None
    fit_report: FitReport | None = None
    gap_analysis: GapAnalysis | None = None
    tailored_resume: TailoredResume | None = None
    cover_letter: str | None = None
    critique: Critique | None = None
    revision_count: int = 0
    trace: list[str] = Field(default_factory=list)
    errors: list[dict[str, str]] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str
    models: dict[str, str]
    checkpoint_backend: str
