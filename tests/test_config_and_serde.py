"""Configuration validation and checkpoint-serialization hardening."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from job_agent.config import Settings, get_settings
from job_agent.schemas import EvidenceStrength, FitReport, RequirementAssessment, Verdict
from job_agent.serde import ALLOWED_TYPES, build_serializer


def test_missing_api_key_fails_loudly():
    """A missing key must fail at startup, not inside an agent node."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, groq_api_key=None)  # type: ignore[arg-type]


def test_blank_api_key_is_rejected():
    with pytest.raises(ValidationError, match="empty"):
        Settings(_env_file=None, groq_api_key="   ")  # type: ignore[arg-type]


def test_api_key_is_not_leaked_by_repr():
    settings = Settings(_env_file=None, groq_api_key="gsk_super_secret")  # type: ignore[arg-type]
    assert "gsk_super_secret" not in repr(settings)
    assert settings.groq_api_key.get_secret_value() == "gsk_super_secret"


def test_settings_are_cached():
    assert get_settings() is get_settings()


def test_checkpoint_parent_directory_is_created(tmp_path):
    target = tmp_path / "nested" / "deeper" / "cp.sqlite"
    settings = Settings(_env_file=None, groq_api_key="gsk_x", checkpoint_path=target)  # type: ignore[arg-type]
    assert settings.checkpoint_path.parent.is_dir()


@pytest.mark.parametrize("backend", ["sqlite", "memory"])
def test_valid_checkpoint_backends(backend):
    assert Settings(
        _env_file=None, groq_api_key="gsk_x", checkpoint_backend=backend
    ).checkpoint_backend == backend


def test_invalid_checkpoint_backend_is_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, groq_api_key="gsk_x", checkpoint_backend="redis")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Serializer
# --------------------------------------------------------------------------- #
def test_every_state_type_round_trips():
    """If a schema is added to the state but not the allowlist, this fails."""
    serde = build_serializer()
    payload = {
        "assessments": [
            RequirementAssessment(
                requirement_id="a",
                strength=EvidenceStrength.PARTIAL,
                confidence=0.7,
                evidence="quoted",
            )
        ],
        "fit_report": FitReport(
            fit_score=61.0,
            must_have_coverage=70.0,
            nice_to_have_coverage=25.0,
            verdict=Verdict.STRETCH,
        ),
    }
    back = serde.loads_typed(serde.dumps_typed(payload))

    assessment = back["assessments"][0]
    assert assessment.strength is EvidenceStrength.PARTIAL
    assert assessment.credit == 0.5  # the enum survived as an enum, not a str
    assert back["fit_report"].verdict is Verdict.STRETCH


def test_allowlist_covers_the_public_schema_surface():
    """Guards against a new schema silently relying on permissive decoding."""
    import inspect

    from job_agent import schemas

    public = {
        obj
        for _, obj in inspect.getmembers(schemas, inspect.isclass)
        if obj.__module__ == "job_agent.schemas"
    }
    missing = public - set(ALLOWED_TYPES)
    assert not missing, f"not in serde.ALLOWED_TYPES: {sorted(c.__name__ for c in missing)}"


# --------------------------------------------------------------------------- #
# Retry policy
# --------------------------------------------------------------------------- #
def test_null_lists_from_the_model_are_accepted():
    """Groq validates tool arguments server-side and models emit null lists.

    A plain `list[str]` schema makes Groq reject the call with a 400 before the
    response reaches this process, killing the run non-deterministically.
    """
    from job_agent.schemas import CandidateProfile

    profile = CandidateProfile.model_validate(
        {"name": "X", "skills": ["Python"], "projects": None, "certifications": None}
    )
    assert profile.projects == []
    assert profile.certifications == []


def test_nullable_list_schema_permits_null():
    from job_agent.schemas import CandidateProfile

    schema = CandidateProfile.model_json_schema()["properties"]["projects"]
    assert {"type": "null"} in schema["anyOf"]


class _FakeResponse:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


class _ProviderError(Exception):
    def __init__(self, status_code: int, body: str = "") -> None:
        super().__init__(body or f"HTTP {status_code}")
        self.response = _FakeResponse(status_code)
        self.body = body


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (ValueError("not retryable"), False),
        (KeyError("programming error"), False),
        (ConnectionError("transient"), True),
        (TimeoutError("transient"), True),
        (_ProviderError(500), True),
        (_ProviderError(503), True),
        (_ProviderError(429), True),
        (_ProviderError(401, "invalid api key"), False),
        (_ProviderError(404, "no such model"), False),
        # A model that emitted a non-conforming tool call: retry, since the
        # identical request usually succeeds.
        (_ProviderError(400, "tool_use_failed: did not match schema"), True),
        # Any other 400 is a real client error.
        (_ProviderError(400, "max_tokens must be positive"), False),
    ],
)
def test_retry_predicate(exc, expected):
    from job_agent.graphs.main_graph import _should_retry

    assert _should_retry(exc) is expected


def test_validation_errors_are_retried():
    """With structured output, a bad generation surfaces as a ValidationError."""
    from job_agent.graphs.main_graph import _should_retry
    from job_agent.schemas import RequirementAssessment

    try:
        RequirementAssessment(requirement_id="x", strength="not-a-strength")  # type: ignore[arg-type]
    except ValidationError as exc:
        assert _should_retry(exc) is True
    else:  # pragma: no cover
        pytest.fail("expected a ValidationError")
