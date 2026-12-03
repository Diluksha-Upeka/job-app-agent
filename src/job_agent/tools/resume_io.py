"""Resume ingestion from pasted text or an uploaded PDF/TXT file."""

from __future__ import annotations

import io
import re
from pathlib import Path

from job_agent.observability import get_logger

log = get_logger(__name__)

MIN_RESUME_CHARS = 120


class ResumeReadError(RuntimeError):
    """Raised when an uploaded resume yields no usable text."""


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\x00", "")
    # PDF extraction frequently leaves hyphenated line breaks mid-word.
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract_resume_text(
    *,
    pasted: str | None = None,
    file_bytes: bytes | None = None,
    filename: str | None = None,
) -> str:
    """Return clean resume text from whichever input was supplied.

    Pasted text wins when both are present: it is what the user most recently
    looked at.
    """
    if pasted and pasted.strip():
        cleaned = _clean(pasted)
        if len(cleaned) < MIN_RESUME_CHARS:
            raise ResumeReadError(
                f"That resume is only {len(cleaned)} characters. Paste the full text."
            )
        return cleaned

    if file_bytes is None:
        raise ResumeReadError("No resume provided.")

    suffix = Path(filename or "").suffix.lower()

    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise ResumeReadError("pypdf is not installed; paste the text instead.") from exc

        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            pages = [page.extract_text() or "" for page in reader.pages]
        except Exception as exc:
            raise ResumeReadError(
                f"Could not read that PDF ({type(exc).__name__}). Paste the text instead."
            ) from exc

        cleaned = _clean("\n".join(pages))
        if len(cleaned) < MIN_RESUME_CHARS:
            raise ResumeReadError(
                "That PDF produced almost no text -- it is probably a scan. "
                "Paste the resume text instead."
            )
        log.info("extracted resume from pdf pages=%d chars=%d", len(pages), len(cleaned))
        return cleaned

    if suffix in {".txt", ".md", ""}:
        cleaned = _clean(file_bytes.decode("utf-8", errors="replace"))
        if len(cleaned) < MIN_RESUME_CHARS:
            raise ResumeReadError("That file produced almost no text.")
        return cleaned

    raise ResumeReadError(f"Unsupported resume format '{suffix}'. Use PDF, TXT or MD.")
