"""Pydantic contracts for every LLM boundary.

Nothing in this system parses free-form model prose. Each agent binds one of
these models via `llm.with_structured_output(...)`, so a malformed response
raises a validation error that the node retry policy can act on, instead of
silently producing empty lists.

A note on `NullableList`
------------------------
Groq validates tool-call arguments against the generated JSON schema
*server-side*, and it is stricter than Pydantic. Models routinely emit
`"projects": null` for an empty list, which a plain `list[str]` schema rejects
with a 400 before the response ever reaches this process -- killing the run
non-deterministically. Declaring those fields nullable and coercing `None` to
`[]` on the way in makes the contract match what models actually produce,
while callers still always see a list.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal, TypeVar

from pydantic import BaseModel, BeforeValidator, Field, field_validator

T = TypeVar("T")


def _coerce_none_to_empty(value: Any) -> Any:
    """Treat a null list as an empty one."""
    return [] if value is None else value


_NullableList = BeforeValidator(_coerce_none_to_empty)

# Read as "a list of T that tolerates null on the wire".
NullableList = Annotated[list[T] | None, _NullableList]


# --------------------------------------------------------------------------- #
# Enums
# --------------------------------------------------------------------------- #
class Criticality(StrEnum):
    MUST_HAVE = "must_have"
    NICE_TO_HAVE = "nice_to_have"


class EvidenceStrength(StrEnum):
    STRONG = "strong"
    PARTIAL = "partial"
    NONE = "none"


class Verdict(StrEnum):
    STRONG_APPLY = "strong_apply"
    APPLY = "apply"
    STRETCH = "stretch"
    SKIP = "skip"


class NextStep(StrEnum):
    """The action space the supervisor can choose from."""

    SCORE_REQUIREMENTS = "score_requirements"
    ADVISE = "advise"
    TAILOR_RESUME = "tailor_resume"
    WRITE_LETTER = "write_letter"
    FINALIZE = "finalize"


# --------------------------------------------------------------------------- #
# Job description parsing
# --------------------------------------------------------------------------- #
class Requirement(BaseModel):
    """One atomic, independently assessable requirement from the posting."""

    id: str = Field(description="Short stable slug, e.g. 'python-3y'.")
    text: str = Field(description="The requirement in one sentence.")
    criticality: Criticality = Criticality.MUST_HAVE
    category: Literal["technical", "experience", "education", "soft", "domain"] = (
        "technical"
    )

    @field_validator("id")
    @classmethod
    def _slugify(cls, v: str) -> str:
        cleaned = "".join(c if c.isalnum() else "-" for c in v.lower()).strip("-")
        return cleaned or "requirement"


class JobSpec(BaseModel):
    """Normalized job posting."""

    title: str = "Unknown role"
    company: str = "Unknown company"
    location: str | None = None
    seniority: Literal[
        "intern", "junior", "mid", "senior", "staff", "lead", "unknown"
    ] = "unknown"
    min_years_experience: float | None = Field(default=None, ge=0, le=50)
    requirements: NullableList[Requirement] = Field(default_factory=list)
    responsibilities: NullableList[str] = Field(default_factory=list)
    tech_stack: NullableList[str] = Field(default_factory=list)
    culture_signals: NullableList[str] = Field(
        default_factory=list,
        description="Phrases revealing what the team values; used to tune letter tone.",
    )

    @property
    def must_haves(self) -> list[Requirement]:
        return [r for r in self.requirements or [] if r.criticality is Criticality.MUST_HAVE]


# --------------------------------------------------------------------------- #
# Resume parsing
# --------------------------------------------------------------------------- #
class ExperienceItem(BaseModel):
    role: str
    organisation: str | None = None
    duration_months: int | None = Field(default=None, ge=0, le=720)
    highlights: NullableList[str] = Field(default_factory=list)


class CandidateProfile(BaseModel):
    """Normalized resume."""

    name: str | None = None
    headline: str | None = None
    total_years_experience: float | None = Field(default=None, ge=0, le=60)
    skills: NullableList[str] = Field(default_factory=list)
    experience: NullableList[ExperienceItem] = Field(default_factory=list)
    education: NullableList[str] = Field(default_factory=list)
    projects: NullableList[str] = Field(default_factory=list)
    certifications: NullableList[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Per-requirement scoring (the Send() map step)
# --------------------------------------------------------------------------- #
class RequirementAssessment(BaseModel):
    """A single map-worker's verdict on one requirement."""

    requirement_id: str
    requirement_text: str = ""
    criticality: Criticality = Criticality.MUST_HAVE
    strength: EvidenceStrength
    confidence: Annotated[float, Field(ge=0.0, le=1.0)] = 0.5
    evidence: str = Field(
        default="",
        description="Verbatim-ish quote from the resume supporting the rating.",
    )
    reasoning: str = ""

    @property
    def credit(self) -> float:
        """Fraction of this requirement considered satisfied."""
        return {
            EvidenceStrength.STRONG: 1.0,
            EvidenceStrength.PARTIAL: 0.5,
            EvidenceStrength.NONE: 0.0,
        }[self.strength]


# --------------------------------------------------------------------------- #
# Aggregated fit
# --------------------------------------------------------------------------- #
class FitReport(BaseModel):
    """Deterministically computed from the assessments -- no LLM involved."""

    fit_score: Annotated[float, Field(ge=0.0, le=100.0)]
    must_have_coverage: Annotated[float, Field(ge=0.0, le=100.0)]
    nice_to_have_coverage: Annotated[float, Field(ge=0.0, le=100.0)]
    verdict: Verdict
    matched: NullableList[str] = Field(default_factory=list)
    partial: NullableList[str] = Field(default_factory=list)
    missing: NullableList[str] = Field(default_factory=list)
    blocking_gaps: NullableList[str] = Field(
        default_factory=list,
        description="Must-have requirements with no supporting evidence at all.",
    )


# --------------------------------------------------------------------------- #
# Supervisor routing
# --------------------------------------------------------------------------- #
class RoutingDecision(BaseModel):
    """The supervisor's structured choice of the next node."""

    next_step: NextStep
    rationale: str = Field(default="", description="One sentence, for the audit trail.")


# --------------------------------------------------------------------------- #
# Gap analysis / advice
# --------------------------------------------------------------------------- #
class GapRemedy(BaseModel):
    requirement_id: str = ""
    gap: str
    criticality: Criticality = Criticality.MUST_HAVE
    two_week_action: str = Field(description="Something concrete and finishable.")
    reframing: str = Field(
        default="",
        description="How to honestly position existing experience against this gap.",
    )


class GapAnalysis(BaseModel):
    remedies: NullableList[GapRemedy] = Field(default_factory=list)
    overall_assessment: str = ""
    recommended_verdict: Verdict = Verdict.APPLY


# --------------------------------------------------------------------------- #
# Generation + reflection
# --------------------------------------------------------------------------- #
class CoverLetter(BaseModel):
    opening_hook: str
    body: str
    closing: str
    word_count: int = 0

    def render(self) -> str:
        return f"{self.opening_hook}\n\n{self.body}\n\n{self.closing}".strip()


class CritiqueDimension(BaseModel):
    name: Literal["specificity", "honesty", "relevance", "tone", "concision"]
    score: Annotated[float, Field(ge=0.0, le=10.0)]
    issue: str = ""


class Critique(BaseModel):
    """Evaluator output driving the writer/critic reflection loop."""

    overall_score: Annotated[float, Field(ge=0.0, le=10.0)]
    dimensions: NullableList[CritiqueDimension] = Field(default_factory=list)
    required_fixes: NullableList[str] = Field(default_factory=list)
    verbatim_cliches: NullableList[str] = Field(
        default_factory=list, description="Phrases to delete outright."
    )
    approved: bool = False


class ResumeBullet(BaseModel):
    original: str = ""
    rewritten: str
    targets_requirement_id: str = ""


class TailoredResume(BaseModel):
    headline: str = ""
    summary: str = ""
    rewritten_bullets: NullableList[ResumeBullet] = Field(default_factory=list)
    skills_to_surface: NullableList[str] = Field(default_factory=list)
    keywords_for_ats: NullableList[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Human-in-the-loop payloads
# --------------------------------------------------------------------------- #
class HumanReviewRequest(BaseModel):
    """What the graph shows the human when it interrupts."""

    kind: Literal["pre_write_direction"] = "pre_write_direction"
    fit_report: FitReport
    job_title: str
    company: str
    blocking_gaps: NullableList[str] = Field(default_factory=list)
    question: str = "Any direction before I draft the application material?"
    suggested_tones: NullableList[str] = Field(
        default_factory=lambda: ["professional", "warm", "direct", "technical"]
    )


class HumanDirection(BaseModel):
    """What the human sends back on resume."""

    approved: bool = True
    tone: str = "professional"
    emphasise: NullableList[str] = Field(default_factory=list)
    avoid: NullableList[str] = Field(default_factory=list)
    extra_context: str = ""
    skip_resume_tailoring: bool = False
