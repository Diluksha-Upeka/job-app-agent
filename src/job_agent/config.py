"""Typed, validated application configuration.

All runtime knobs live here so that nothing in the graph reads os.environ
directly. Validation happens once, at import of `settings`, which turns a
missing API key into a readable startup error instead of a traceback from
deep inside an agent node.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment-driven settings. See .env.example for the full surface."""

    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Provider credentials -------------------------------------------------
    groq_api_key: SecretStr = Field(
        ...,
        description="Groq API key. Required. Get one at https://console.groq.com/keys",
    )

    # --- Model tiers ----------------------------------------------------------
    # Tiering is a cost lever: the `fast` tier handles high-volume, low-judgement
    # work (routing decisions, one call per job requirement), while `heavy`
    # handles parsing, critique and generation.
    model_heavy: str = "openai/gpt-oss-120b"
    model_fast: str = "openai/gpt-oss-20b"
    model_fallback: str = "qwen/qwen3.8-27b"

    temperature_analytical: float = 0.0
    temperature_creative: float = 0.6

    # --- Resilience -----------------------------------------------------------
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 2
    node_max_attempts: int = 3
    requests_per_second: float = Field(
        default=8.0,
        description="Client-side rate limit, shared across all agents, to stay "
        "inside Groq's per-minute quota during Send() fan-out.",
    )
    max_concurrent_scorers: int = Field(
        default=6,
        description="Upper bound on the Send() fan-out width per run.",
    )

    # --- Graph behaviour ------------------------------------------------------
    fit_score_threshold: float = Field(
        default=55.0,
        description="Below this score the supervisor routes to the advisor "
        "instead of generating application material.",
    )
    max_revision_cycles: int = Field(
        default=2,
        description="Hard cap on the writer <-> critic reflection loop.",
    )
    critic_pass_threshold: float = Field(
        default=8.0,
        description="Critic score (0-10) at or above which the draft ships.",
    )
    enable_human_review: bool = Field(
        default=True,
        description="When true the graph interrupts for human direction before "
        "writing. Disable for fully automated batch runs.",
    )

    # --- Persistence ----------------------------------------------------------
    checkpoint_backend: Literal["sqlite", "memory"] = "sqlite"
    checkpoint_path: Path = REPO_ROOT / "data" / "checkpoints.sqlite"
    store_path: Path = REPO_ROOT / "data" / "store.sqlite"

    # --- Fetching -------------------------------------------------------------
    fetch_timeout_seconds: float = 15.0
    fetch_max_chars: int = 12_000
    user_agent: str = (
        "Mozilla/5.0 (compatible; JobAppAgent/1.0; +https://github.com/job-app-agent)"
    )

    # --- Observability --------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "console"] = "console"
    langsmith_tracing: bool = False
    langsmith_project: str = "job-app-agent"

    @field_validator("groq_api_key")
    @classmethod
    def _non_empty_key(cls, v: SecretStr) -> SecretStr:
        if not v.get_secret_value().strip():
            raise ValueError(
                "GROQ_API_KEY is empty. Copy .env.example to .env and set a real key."
            )
        return v

    @field_validator("checkpoint_path", "store_path")
    @classmethod
    def _ensure_parent(cls, v: Path) -> Path:
        v.parent.mkdir(parents=True, exist_ok=True)
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings singleton.

    Cached so that a bad environment fails once, loudly, rather than on every
    node invocation.
    """
    return Settings()  # type: ignore[call-arg]
