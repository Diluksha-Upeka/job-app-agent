"""Long-term, cross-thread memory.

The checkpointer remembers one *run*; the store remembers the *user*. A
candidate profile parsed in January is still valid in March, so we cache it
under a namespace keyed by user id and reuse it across threads -- which is
what lets the resume-parsing node be skipped entirely on repeat runs.
"""

from __future__ import annotations

import hashlib
from typing import Any

from langgraph.store.base import BaseStore

from job_agent.observability import get_logger
from job_agent.schemas import CandidateProfile

log = get_logger(__name__)

PROFILE_NAMESPACE = ("candidates", "profiles")
APPLICATION_NAMESPACE = ("candidates", "applications")


def resume_fingerprint(resume_text: str) -> str:
    """Stable key for a resume's content, so an edited resume re-parses."""
    return hashlib.sha256(resume_text.strip().encode("utf-8")).hexdigest()[:16]


def load_cached_profile(
    store: BaseStore | None, user_id: str, resume_text: str
) -> CandidateProfile | None:
    if store is None:
        return None
    key = f"{user_id}:{resume_fingerprint(resume_text)}"
    try:
        item = store.get(PROFILE_NAMESPACE, key)
    except Exception as exc:
        log.warning("profile cache read failed: %s", exc)
        return None
    if item is None:
        return None
    try:
        profile = CandidateProfile.model_validate(item.value)
    except Exception as exc:
        log.warning("cached profile was unreadable, ignoring: %s", exc)
        return None
    log.info("reusing cached candidate profile key=%s", key)
    return profile


def save_profile(
    store: BaseStore | None,
    user_id: str,
    resume_text: str,
    profile: CandidateProfile,
) -> None:
    if store is None:
        return
    key = f"{user_id}:{resume_fingerprint(resume_text)}"
    try:
        store.put(PROFILE_NAMESPACE, key, profile.model_dump(mode="json"))
    except Exception as exc:
        log.warning("profile cache write failed: %s", exc)


def record_application(
    store: BaseStore | None, user_id: str, run_id: str, summary: dict[str, Any]
) -> None:
    """Append a run summary so the user can see their application history."""
    if store is None:
        return
    try:
        store.put(APPLICATION_NAMESPACE, f"{user_id}:{run_id}", summary)
    except Exception as exc:
        log.warning("application history write failed: %s", exc)


def list_applications(store: BaseStore | None, user_id: str) -> list[dict[str, Any]]:
    if store is None:
        return []
    try:
        items = store.search(APPLICATION_NAMESPACE, filter={"user_id": user_id})
    except Exception as exc:
        log.warning("application history read failed: %s", exc)
        return []
    return [dict(item.value) for item in items]
