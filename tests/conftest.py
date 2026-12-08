"""Test fixtures.

The whole suite runs offline. `fake_llm` patches `job_agent.llm.get_llm` to
return a stub whose `with_structured_output(schema)` yields canned Pydantic
objects, so the real `structured()` helper, the real prompts and the real
graph topology are all exercised -- only the network call is replaced.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from typing import Any

import pytest

# Must be set before job_agent.config is imported anywhere.
os.environ.setdefault("GROQ_API_KEY", "gsk_test_key_not_real")
os.environ.setdefault("CHECKPOINT_BACKEND", "memory")
os.environ.setdefault("LOG_LEVEL", "WARNING")

from langchain_core.runnables import RunnableLambda

from job_agent.schemas import (
    CandidateProfile,
    CoverLetter,
    Criticality,
    Critique,
    CritiqueDimension,
    EvidenceStrength,
    ExperienceItem,
    GapAnalysis,
    GapRemedy,
    JobSpec,
    NextStep,
    Requirement,
    RequirementAssessment,
    ResumeBullet,
    RoutingDecision,
    TailoredResume,
)

JOB_TEXT = """
Senior Machine Learning Engineer at Nimbus Analytics (Remote, EU)

We need someone to own our recommendation pipeline end to end.

Required:
- 5+ years of professional Python
- Production experience with PyTorch
- Experience deploying models on Kubernetes
- Strong SQL

Nice to have:
- Experience with feature stores
- Rust

You will ship weekly, own your work, and pair with the data team often.
""".strip()

RESUME_TEXT = """
Priya Raman
Machine Learning Engineer | 6 years

EXPERIENCE
Senior ML Engineer, Orbital Data (2021-2026)
- Built and shipped a PyTorch ranking model serving 4M requests/day
- Wrote the Python feature pipeline backing all production models
- Authored 200+ SQL transformations in dbt for the analytics warehouse

ML Engineer, Hallibrook (2020-2021)
- Trained churn models in scikit-learn
- Containerised training jobs with Docker

SKILLS
Python, PyTorch, SQL, dbt, Docker, Airflow, pandas

EDUCATION
MSc Computer Science, TU Delft
""".strip()


def _default_job_spec() -> JobSpec:
    return JobSpec(
        title="Senior Machine Learning Engineer",
        company="Nimbus Analytics",
        location="Remote, EU",
        seniority="senior",
        min_years_experience=5,
        requirements=[
            Requirement(id="python-5y", text="5+ years of professional Python", criticality=Criticality.MUST_HAVE, category="technical"),
            Requirement(id="pytorch-prod", text="Production experience with PyTorch", criticality=Criticality.MUST_HAVE, category="technical"),
            Requirement(id="kubernetes", text="Experience deploying models on Kubernetes", criticality=Criticality.MUST_HAVE, category="technical"),
            Requirement(id="sql", text="Strong SQL", criticality=Criticality.MUST_HAVE, category="technical"),
            Requirement(id="feature-stores", text="Experience with feature stores", criticality=Criticality.NICE_TO_HAVE, category="technical"),
            Requirement(id="rust", text="Rust", criticality=Criticality.NICE_TO_HAVE, category="technical"),
        ],
        responsibilities=["Own the recommendation pipeline end to end"],
        tech_stack=["Python", "PyTorch", "Kubernetes", "SQL"],
        culture_signals=["ship weekly", "own your work", "pair often"],
    )


def _default_profile() -> CandidateProfile:
    return CandidateProfile(
        name="Priya Raman",
        headline="Machine Learning Engineer | 6 years",
        total_years_experience=6,
        skills=["Python", "PyTorch", "SQL", "dbt", "Docker", "Airflow", "pandas"],
        experience=[
            ExperienceItem(
                role="Senior ML Engineer",
                organisation="Orbital Data",
                duration_months=60,
                highlights=["Built a PyTorch ranking model serving 4M requests/day"],
            )
        ],
        education=["MSc Computer Science, TU Delft"],
    )


# Per-requirement verdicts the fake scorer hands back.
_SCORER_SCRIPT: dict[str, tuple[EvidenceStrength, float, str]] = {
    "python-5y": (EvidenceStrength.STRONG, 0.95, "Wrote the Python feature pipeline backing all production models"),
    "pytorch-prod": (EvidenceStrength.STRONG, 0.9, "Built and shipped a PyTorch ranking model serving 4M requests/day"),
    "kubernetes": (EvidenceStrength.NONE, 0.8, ""),
    "sql": (EvidenceStrength.STRONG, 0.85, "Authored 200+ SQL transformations in dbt"),
    "feature-stores": (EvidenceStrength.PARTIAL, 0.5, "Wrote the Python feature pipeline"),
    "rust": (EvidenceStrength.NONE, 0.9, ""),
}


class FakeStructuredModel:
    """Stand-in for a chat model bound to a Pydantic schema."""

    def __init__(self, registry: dict[type, Callable[[dict[str, Any]], Any]], calls: list[str]):
        self._registry = registry
        self._calls = calls

    def with_structured_output(self, schema: type, **_: Any) -> RunnableLambda:
        def _respond(prompt_value: Any) -> Any:
            self._calls.append(schema.__name__)
            text = _prompt_text(prompt_value)
            factory = self._registry.get(schema)
            if factory is None:
                raise AssertionError(f"No fake response registered for {schema.__name__}")
            return factory({"text": text})

        return RunnableLambda(_respond)

    def with_fallbacks(self, *_: Any, **__: Any) -> FakeStructuredModel:
        return self


# No `^` anchor: ChatPromptValue.to_string() prefixes the line with "Human: ".
_REQUIREMENT_RE = re.compile(r"Requirement \([^)]*\):\s*(.+)")


def _requirement_under_assessment(prompt: str) -> str:
    """Pull the single requirement line out of a scorer prompt."""
    match = _REQUIREMENT_RE.search(prompt)
    if match is None:
        raise AssertionError(f"scorer prompt had no Requirement line:\n{prompt[:400]}")
    return match.group(1).strip()


def _prompt_text(prompt_value: Any) -> str:
    if hasattr(prompt_value, "to_string"):
        return prompt_value.to_string()
    if hasattr(prompt_value, "messages"):
        return "\n".join(str(getattr(m, "content", m)) for m in prompt_value.messages)
    return str(prompt_value)


class FakeLLM:
    """Handle returned by the `fake_llm` fixture."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.critique_scores: list[float] = [9.2]
        self.routing_override: NextStep | None = None
        self.registry: dict[type, Callable[[dict[str, Any]], Any]] = {
            JobSpec: lambda _: _default_job_spec(),
            CandidateProfile: lambda _: _default_profile(),
            RequirementAssessment: self._assessment,
            RoutingDecision: self._routing,
            GapAnalysis: lambda _: GapAnalysis(
                remedies=[
                    GapRemedy(
                        requirement_id="kubernetes",
                        gap="No Kubernetes deployment experience",
                        two_week_action="Deploy the existing ranking model to a local k3s cluster and write up the manifests",
                        reframing="Docker-based containerisation of training jobs is the adjacent skill to lead with",
                    )
                ],
                overall_assessment="Strong modelling background, thin on deployment.",
            ),
            TailoredResume: lambda _: TailoredResume(
                headline="ML Engineer -- production ranking systems",
                summary="Six years building and shipping ranking models.",
                rewritten_bullets=[
                    ResumeBullet(
                        original="Built and shipped a PyTorch ranking model serving 4M requests/day",
                        rewritten="Shipped a PyTorch ranking model serving 4M requests/day",
                        targets_requirement_id="pytorch-prod",
                    ),
                    # Fabricated figure: the verifier must drop this one.
                    ResumeBullet(
                        original="Containerised training jobs with Docker",
                        rewritten="Containerised training jobs with Docker across 47 clusters",
                        targets_requirement_id="kubernetes",
                    ),
                ],
                skills_to_surface=["PyTorch", "SQL"],
                keywords_for_ats=["PyTorch", "ranking", "SQL"],
            ),
            CoverLetter: lambda _: CoverLetter(
                opening_hook="Your recommendation pipeline needs someone who has already shipped one.",
                body="At Orbital Data I built a PyTorch ranking model serving 4M requests a day, and wrote the Python feature pipeline behind every production model we ran. Kubernetes is the one gap: my deployment work has been Docker-based, and I would be ramping on your cluster setup in the first weeks.",
                closing="Happy to walk through the ranking architecture whenever suits.",
                word_count=62,
            ),
            Critique: self._critique,
        }

    def _assessment(self, ctx: dict[str, Any]) -> RequirementAssessment:
        """Look up the scripted verdict for the requirement under assessment.

        Matching must use *only* the requirement line. The prompt also embeds
        the full resume, so matching against the whole prompt made every
        requirement look like a Python match and silently flattened the
        fixture to all-STRONG.
        """
        requirement = _requirement_under_assessment(ctx["text"])
        for req_id, (strength, confidence, evidence) in _SCORER_SCRIPT.items():
            hint = req_id.split("-")[0]
            if hint.lower() in requirement.lower():
                return RequirementAssessment(
                    requirement_id=req_id,
                    strength=strength,
                    confidence=confidence,
                    evidence=evidence,
                    reasoning="scripted",
                )
        raise AssertionError(
            f"No scripted assessment for requirement {requirement!r}"
        )

    def _routing(self, _: dict[str, Any]) -> RoutingDecision:
        if self.routing_override is not None:
            return RoutingDecision(next_step=self.routing_override, rationale="test override")
        return RoutingDecision(next_step=NextStep.ADVISE, rationale="scripted")

    def _critique(self, _: dict[str, Any]) -> Critique:
        score = self.critique_scores.pop(0) if self.critique_scores else 9.5
        return Critique(
            overall_score=score,
            dimensions=[CritiqueDimension(name="honesty", score=score)],
            required_fixes=[] if score >= 8 else ["Cut the second paragraph's unsupported claim"],
            verbatim_cliches=[] if score >= 8 else ["proven track record"],
            approved=score >= 8,
        )

    def count(self, schema_name: str) -> int:
        return sum(1 for c in self.calls if c == schema_name)


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> FakeLLM:
    handle = FakeLLM()
    model = FakeStructuredModel(handle.registry, handle.calls)
    monkeypatch.setattr("job_agent.llm.get_llm", lambda *a, **k: model)
    return handle


@pytest.fixture
def job_text() -> str:
    return JOB_TEXT


@pytest.fixture
def resume_text() -> str:
    return RESUME_TEXT


@pytest.fixture
def job_spec() -> JobSpec:
    return _default_job_spec()


@pytest.fixture
def profile() -> CandidateProfile:
    return _default_profile()


@pytest.fixture
def assessments() -> list[RequirementAssessment]:
    spec = _default_job_spec()
    out = []
    for req in spec.requirements:
        strength, confidence, evidence = _SCORER_SCRIPT[req.id]
        out.append(
            RequirementAssessment(
                requirement_id=req.id,
                requirement_text=req.text,
                criticality=req.criticality,
                strength=strength,
                confidence=confidence,
                evidence=evidence,
            )
        )
    return out


@pytest.fixture
def batch_mode(monkeypatch: pytest.MonkeyPatch):
    """Disable the human-review interrupt, as a batch deployment would.

    Exercises the `enable_human_review=False` path, where the graph synthesises
    a default direction and runs end to end without suspending.
    """
    from job_agent.config import get_settings

    patched = get_settings().model_copy(update={"enable_human_review": False})
    monkeypatch.setattr("job_agent.agents.human_review.get_settings", lambda: patched)
    return patched
