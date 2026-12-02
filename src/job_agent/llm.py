"""Tiered Groq model registry with rate limiting and provider fallback.

Three things matter here for production use:

1. **Tiering.** `ModelTier.FAST` is pointed at a small model and used for the
   high-volume work (one call per job requirement, plus routing). `HEAVY` is
   reserved for parsing, critique and generation. On a fan-out of 12
   requirements this is the difference between 12 large-model calls and 12
   small ones.
2. **One shared rate limiter.** Every client is constructed with the *same*
   `InMemoryRateLimiter` instance, so a wide `Send()` fan-out throttles itself
   instead of tripping Groq's per-minute quota.
3. **Fallback.** `with_fallbacks` means a single model being overloaded
   degrades quality rather than failing the run.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Any, TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.runnables import Runnable
from langchain_groq import ChatGroq
from pydantic import BaseModel

from job_agent.config import get_settings
from job_agent.observability import get_logger

log = get_logger(__name__)

TSchema = TypeVar("TSchema", bound=BaseModel)


class ModelTier(StrEnum):
    FAST = "fast"
    HEAVY = "heavy"


@lru_cache(maxsize=1)
def _rate_limiter() -> InMemoryRateLimiter:
    """Process-wide token bucket shared by every model client."""
    settings = get_settings()
    return InMemoryRateLimiter(
        requests_per_second=settings.requests_per_second,
        check_every_n_seconds=0.05,
        max_bucket_size=max(1.0, settings.requests_per_second),
    )


def _build(model: str, temperature: float) -> ChatGroq:
    settings = get_settings()
    return ChatGroq(
        model=model,
        temperature=temperature,
        api_key=settings.groq_api_key,
        timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        rate_limiter=_rate_limiter(),
    )


@lru_cache(maxsize=16)
def get_llm(
    tier: ModelTier = ModelTier.HEAVY,
    *,
    creative: bool = False,
) -> BaseChatModel:
    """Return a cached, rate-limited chat model with a fallback attached.

    Clients are cached per (tier, creative) pair -- constructing a ChatGroq per
    node invocation would rebuild an httpx connection pool on every call.
    """
    settings = get_settings()
    temperature = (
        settings.temperature_creative if creative else settings.temperature_analytical
    )
    primary_name = (
        settings.model_fast if tier is ModelTier.FAST else settings.model_heavy
    )

    primary = _build(primary_name, temperature)
    fallback = _build(settings.model_fallback, temperature)

    log.debug("built llm tier=%s model=%s temp=%s", tier, primary_name, temperature)
    return primary.with_fallbacks([fallback])  # type: ignore[return-value]


def structured(
    schema: type[TSchema],
    *,
    tier: ModelTier = ModelTier.HEAVY,
    creative: bool = False,
) -> Runnable[Any, TSchema]:
    """A model constrained to emit `schema`.

    This is the only way agents in this project talk to a model. Returning a
    validated Pydantic object means a bad generation surfaces as a
    `ValidationError`, which the node's `RetryPolicy` retries -- rather than as
    an empty list that quietly corrupts the fit score.
    """
    llm = get_llm(tier, creative=creative)
    return llm.with_structured_output(schema)  # type: ignore[return-value]


def reset_cache() -> None:
    """Drop cached clients. Used by tests after patching settings."""
    get_llm.cache_clear()
    _rate_limiter.cache_clear()
