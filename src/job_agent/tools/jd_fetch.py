"""Robust job-posting retrieval.

Real job boards are hostile to naive scraping: LinkedIn and Indeed return 403
to a bare client, Workday renders the posting client-side, and many pages wrap
the real content in navigation chrome. This module therefore:

- sends a browser-like header set,
- prefers JSON-LD `JobPosting` metadata when present (most ATS platforms emit
  it, and it is far cleaner than scraped text),
- falls back to main-content heuristics before falling back to full text,
- raises a typed, user-actionable error instead of letting httpx escape.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx
from bs4 import BeautifulSoup

from job_agent.config import get_settings
from job_agent.observability import get_logger

log = get_logger(__name__)

# Sites known to block server-side fetches outright; we fail fast with advice
# rather than burning 15s on a timeout and then a useless parse.
_HOSTILE_HOSTS = (
    "linkedin.com",
    "indeed.com",
    "glassdoor.com",
    "ziprecruiter.com",
)

_MAIN_CONTENT_HINTS = (
    {"name": "main"},
    {"attrs": {"role": "main"}},
    {"attrs": {"class": re.compile(r"job[-_]?(description|details|post)", re.I)}},
    {"attrs": {"id": re.compile(r"job[-_]?(description|details|post)", re.I)}},
    {"name": "article"},
)


class JobFetchError(RuntimeError):
    """Raised when a URL cannot be turned into usable posting text."""


@dataclass(slots=True)
class FetchResult:
    text: str
    source_url: str | None
    method: str  # "raw_text" | "json_ld" | "main_content" | "full_text"


def _looks_like_url(value: str) -> bool:
    return value.strip().lower().startswith(("http://", "https://"))


def _extract_json_ld(soup: BeautifulSoup) -> str | None:
    """Pull description text out of a schema.org JobPosting block."""
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text() or ""
        try:
            data: Any = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue

        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if not isinstance(item, dict):
                continue
            if "JobPosting" not in str(item.get("@type", "")):
                continue
            parts: list[str] = []
            for key in ("title", "hiringOrganization", "jobLocation"):
                value = item.get(key)
                if isinstance(value, str):
                    parts.append(f"{key}: {value}")
                elif isinstance(value, dict) and value.get("name"):
                    parts.append(f"{key}: {value['name']}")
            description = item.get("description", "")
            if description:
                # Descriptions are usually HTML-escaped markup.
                parts.append(
                    BeautifulSoup(description, "html.parser").get_text(
                        separator="\n", strip=True
                    )
                )
            joined = "\n".join(p for p in parts if p).strip()
            if len(joined) > 200:
                return joined
    return None


def _strip_chrome(soup: BeautifulSoup) -> None:
    for tag in soup(
        ["script", "style", "nav", "footer", "header", "aside", "form", "noscript", "svg"]
    ):
        tag.decompose()


def _extract_main_content(soup: BeautifulSoup) -> str | None:
    for hint in _MAIN_CONTENT_HINTS:
        node = soup.find(**hint)  # type: ignore[arg-type]
        if node:
            text = node.get_text(separator="\n", strip=True)
            if len(text) > 400:
                return text
    return None


def _status_message(status: int) -> str:
    """Say what a failed status actually means; a 404 is not a bot block."""
    if status in (404, 410):
        return (
            f"That page wasn't found (HTTP {status}). The posting may have closed, "
            "or the link may be incomplete. Check it opens in your browser, or "
            "paste the job description text instead."
        )
    if status in (401, 403, 429):
        return (
            f"The site refused the request (HTTP {status}). Many job boards block "
            "automated fetching. Paste the job description text instead."
        )
    if status >= 500:
        return (
            f"The site had an error (HTTP {status}). Try again in a minute, or "
            "paste the job description text instead."
        )
    return f"The site returned HTTP {status}. Paste the job description text instead."


def _collapse_blank_lines(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def fetch_job_text(job_input: str, *, client: httpx.Client | None = None) -> FetchResult:
    """Turn a URL or pasted text into clean posting text.

    Pasted text is passed through untouched -- it is always the most reliable
    input, and the UI nudges users toward it when a fetch fails.
    """
    settings = get_settings()
    value = job_input.strip()

    if not value:
        raise JobFetchError("No job description provided.")

    if not _looks_like_url(value):
        return FetchResult(
            text=_collapse_blank_lines(value)[: settings.fetch_max_chars],
            source_url=None,
            method="raw_text",
        )

    lowered = value.lower()
    for host in _HOSTILE_HOSTS:
        if host in lowered:
            raise JobFetchError(
                f"{host} blocks automated fetching. If the posting has an "
                "\"Apply on company website\" link, paste that URL instead; it "
                "usually works. Otherwise copy the job description text from "
                "your browser and paste it."
            )

    headers = {
        "User-Agent": settings.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    owns_client = client is None
    client = client or httpx.Client(
        follow_redirects=True,
        timeout=settings.fetch_timeout_seconds,
        headers=headers,
    )
    try:
        response = client.get(value, headers=headers)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise JobFetchError(_status_message(exc.response.status_code)) from exc
    except httpx.TimeoutException as exc:
        raise JobFetchError(
            f"Fetching the URL timed out after {settings.fetch_timeout_seconds:.0f}s. "
            "Paste the job description text instead."
        ) from exc
    except httpx.HTTPError as exc:
        raise JobFetchError(
            f"Could not reach that URL ({type(exc).__name__}). Paste the job "
            "description text instead."
        ) from exc
    finally:
        if owns_client:
            client.close()

    soup = BeautifulSoup(response.text, "html.parser")

    if (json_ld := _extract_json_ld(soup)) is not None:
        log.info("fetched posting via json-ld chars=%d", len(json_ld))
        return FetchResult(
            _collapse_blank_lines(json_ld)[: settings.fetch_max_chars], value, "json_ld"
        )

    _strip_chrome(soup)

    if (main := _extract_main_content(soup)) is not None:
        log.info("fetched posting via main-content chars=%d", len(main))
        return FetchResult(
            _collapse_blank_lines(main)[: settings.fetch_max_chars],
            value,
            "main_content",
        )

    full = _collapse_blank_lines(soup.get_text(separator="\n", strip=True))
    if len(full) < 300:
        raise JobFetchError(
            "That page had almost no readable text -- it probably renders the "
            "posting with JavaScript. Paste the job description text instead."
        )
    log.info("fetched posting via full-text chars=%d", len(full))
    return FetchResult(full[: settings.fetch_max_chars], value, "full_text")
