"""Pure HTML builders for the Streamlit app.

Every builder returns a string for `st.html`. Model output and fetched job
postings are untrusted, so all interpolated text goes through `esc()`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from html import escape
from typing import Any

# Apple system colours (dark appearance).
GREEN, BLUE, ORANGE, RED, GREY = "#30D158", "#0A84FF", "#FF9F0A", "#FF453A", "#8E8E93"

VERDICTS = {
    "strong_apply": ("Strong apply", GREEN),
    "apply": ("Apply", BLUE),
    "stretch": ("Stretch", ORANGE),
    "skip": ("Skip", RED),
}
STRENGTHS = {
    "strong": ("Strong", GREEN),
    "partial": ("Partial", ORANGE),
    "none": ("Missing", RED),
}

STAGES = ("Intake", "Parse", "Score", "Route", "Review", "Write", "Critique", "Finalize")
STAGE_TITLES = (
    "Reading the posting",
    "Understanding the role",
    "Scoring your fit",
    "Deciding the next step",
    "Waiting for you",
    "Writing",
    "Critiquing the draft",
    "Wrapping up",
)
PHASE_TO_STAGE = {
    "intake": 0,
    "parsing": 1,
    "scoring": 2,
    "aggregating": 2,
    "routing": 3,
    "advising": 3,
    "tailoring": 3,
    "awaiting_human": 4,
    "writing": 5,
    "critiquing": 6,
    "finalizing": 7,
}


def esc(value: Any) -> str:
    return escape("" if value is None else str(value)).replace("\n", "<br>")


def val(value: Any) -> str:
    """Enum or plain string -> its wire value."""
    return str(getattr(value, "value", value))


def pct(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def _verdict(value: Any) -> tuple[str, str]:
    return VERDICTS.get(val(value), ("—", GREY))


# --------------------------------------------------------------------------- #
# Primitives
# --------------------------------------------------------------------------- #
def hero(thread_id: str | None, *, compact: bool = False) -> str:
    if compact:
        pill = f'<span class="ja-pill"><i></i>{esc(thread_id[-8:])}</span>' if thread_id else ""
        return f'<div class="ja-bar-top"><span class="ja-brand"><i></i>Job Agent</span>{pill}</div>'
    return (
        '<div class="ja-hero ja-rise">'
        '<div class="ja-hero-title">Should you<br><span>apply?</span></div>'
        '<div class="ja-hero-sub">Evidence-backed answers, in under a minute.</div></div>'
    )


def label(number: str, text: str) -> str:
    return f'<div class="ja-label"><b>{esc(number)}</b>{esc(text)}</div>'


def chips(items: Iterable[str], tone: str = "") -> str:
    cls = f"ja-chip is-{tone}" if tone else "ja-chip"
    return '<div class="ja-chips">' + "".join(
        f'<span class="{cls}">{esc(i)}</span>' for i in items
    ) + "</div>"


def empty(text: str) -> str:
    return f'<div class="ja-glass ja-empty ja-rise">{esc(text)}</div>'


def error(text: str) -> str:
    return f'<div class="ja-glass ja-error ja-rise"><i></i>{esc(text)}</div>'


def bar(value: float, colour: str | None = None) -> str:
    style = f"width:{pct(value):.0f}%" + (f";--c:{colour}" if colour else "")
    return f'<div class="ja-bar"><i style="{style}"></i></div>'


def meter(name: str, value: float, colour: str | None = None, shown: str | None = None) -> str:
    return (
        f'<div class="ja-meter"><div class="ja-meter-head"><span>{esc(name)}</span>'
        f"<b>{shown or f'{pct(value):.0f}%'}</b></div>{bar(value, colour)}</div>"
    )


# --------------------------------------------------------------------------- #
# Live progress
# --------------------------------------------------------------------------- #
def pipeline(events: Sequence[Mapping[str, Any]], *, running: bool) -> str:
    visited = {PHASE_TO_STAGE.get(e.get("phase", ""), 0) for e in events}
    current = max(visited, default=0)

    dots = []
    for i, name in enumerate(STAGES):
        if i == current and running:
            state = "active"
        elif i in visited:
            state = "done"
        elif i < current:
            state = "skipped"
        else:
            state = "pending"
        dots.append(f'<span class="ja-dot is-{state}" title="{name}"></span>')

    title = STAGE_TITLES[current] if running or current == 4 else "Complete"
    message = esc(events[-1].get("message", "")) if events else "Starting…"
    elapsed = f'{float(events[-1].get("t", 0)):.1f}s' if events else ""
    orb = "ja-orb" if running else "ja-orb is-idle"
    return (
        '<div class="ja-glass ja-run ja-rise">'
        f'<div class="{orb}"></div>'
        f'<div class="ja-run-stage">{title}</div>'
        f'<div class="ja-run-msg">{message}</div>'
        f'<div class="ja-dots">{"".join(dots)}</div>'
        f'<div class="ja-run-time">{elapsed}</div></div>'
    )


# --------------------------------------------------------------------------- #
# Scorecard
# --------------------------------------------------------------------------- #
def scorecard(report: Mapping[str, Any], title: str, company: str) -> str:
    verdict_label, colour = _verdict(report["verdict"])
    fit = pct(report["fit_score"])
    # CSS conic ring, not SVG: st.html's sanitizer strips inline SVG.
    ring = (
        f'<div class="ja-ring" style="--c:{colour};--target:{fit:.1f}">'
        f'<div class="ja-ring-val"><b>{fit:.0f}<small>%</small></b><span>fit</span></div></div>'
    )
    return (
        f'<div class="ja-glass ja-score ja-rise">{ring}'
        f'<div><div class="ja-company">{esc(company)}</div>'
        f'<div class="ja-role">{esc(title)}</div>'
        f'<span class="ja-verdict" style="--c:{colour}">{verdict_label}</span></div>'
        f'<div>{meter("Must-have", report["must_have_coverage"])}'
        f'{meter("Nice-to-have", report["nice_to_have_coverage"])}</div></div>'
    )


def blocking_gaps(gaps: Sequence[str]) -> str:
    return (
        '<div class="ja-glass ja-strip ja-rise" style="--i:1">'
        f'<span class="ja-strip-label">Missing</span>{chips(gaps, "red")}</div>'
    )


# --------------------------------------------------------------------------- #
# Result tabs
# --------------------------------------------------------------------------- #
def evidence(assessments: Sequence[Any]) -> str:
    order = {"strong": 0, "partial": 1, "none": 2}
    ranked = sorted(
        assessments,
        key=lambda a: (val(a.criticality) != "must_have", order.get(val(a.strength), 3)),
    )
    tiles = "".join(
        f'<div class="ja-glass ja-tile ja-rise" style="--i:{i};--c:{colour}">'
        f"<b>{sum(val(a.strength) == key for a in assessments)}</b><span>{name}</span></div>"
        for i, (key, (name, colour)) in enumerate(STRENGTHS.items())
    )

    rows = []
    for a in ranked:
        _, colour = STRENGTHS.get(val(a.strength), ("?", GREY))
        must = val(a.criticality) == "must_have"
        tag = '<span class="ja-tag is-must">Must</span>' if must else '<span class="ja-tag">Nice</span>'
        quote = (
            f'<blockquote class="ja-quote">{esc(a.evidence)}</blockquote>'
            if a.evidence
            else '<div class="ja-none">Nothing in your resume backs this up.</div>'
        )
        reason = f"<span>{esc(a.reasoning)}</span>" if a.reasoning else ""
        rows.append(
            f'<details class="ja-ev"><summary><i style="--c:{colour}"></i>'
            f'<span class="ja-ev-req">{esc(a.requirement_text or a.requirement_id)}</span>'
            f'{tag}<span class="ja-chev"></span></summary>'
            f'<div class="ja-ev-body">{quote}<div class="ja-ev-meta">'
            f"{bar(a.confidence * 100, colour)}<span>{a.confidence:.0%} sure</span>{reason}</div></div></details>"
        )
    return (
        f'<div class="ja-tiles">{tiles}</div>'
        f'<div class="ja-glass ja-list ja-rise" style="--i:3">{"".join(rows)}</div>'
    )


def gap_plan(gaps: Any) -> str:
    verdict_label, colour = _verdict(gaps.recommended_verdict)
    head = (
        '<div class="ja-glass ja-rise" style="margin-bottom:.9rem">'
        f'<span class="ja-verdict" style="--c:{colour}">{verdict_label}</span>'
        f'<p class="ja-lede">{esc(gaps.overall_assessment)}</p></div>'
    )
    cards = []
    for i, remedy in enumerate(gaps.remedies, 1):
        must = val(remedy.criticality) == "must_have"
        tag = '<span class="ja-tag is-must">Must</span>' if must else '<span class="ja-tag">Nice</span>'
        reframe = f"<p>{esc(remedy.reframing)}</p>" if remedy.reframing else ""
        cards.append(
            f'<div class="ja-glass ja-gap ja-rise" style="--i:{i}">{tag}'
            f"<h4>{esc(remedy.gap)}</h4><p>{esc(remedy.two_week_action)}</p>{reframe}</div>"
        )
    return head + f'<div class="ja-grid">{"".join(cards)}</div>'


def letter(text: str) -> str:
    return f'<div class="ja-glass ja-paper ja-rise">{esc(text)}</div>'


def critic(critique: Any, revisions: int) -> str:
    colour = GREEN if critique.approved else ORANGE
    status = "Approved" if critique.approved else "Shipped at cap"
    dims = "".join(
        f'<div class="ja-dim">{meter(d.name, d.score * 10, shown=f"{d.score:.0f}")}</div>'
        for d in critique.dimensions
    )
    fixes = ""
    if critique.required_fixes and not critique.approved:
        fixes = '<ul class="ja-fixes">' + "".join(
            f"<li>{esc(f)}</li>" for f in critique.required_fixes
        ) + "</ul>"
    plural = "revision" if revisions == 1 else "revisions"
    return (
        '<div class="ja-glass ja-critic ja-rise" style="--i:1">'
        '<span class="ja-eyebrow">Critic</span>'
        f'<div class="ja-critic-score"><b>{critique.overall_score:.1f}</b><span>/10</span></div>'
        f'<span class="ja-verdict" style="--c:{colour}">{status}</span>'
        f'<div class="ja-eyebrow" style="margin-top:.8rem">{revisions} {plural}</div>'
        f"{dims}{fixes}</div>"
    )


def tailored(resume: Any) -> str:
    parts = []
    if resume.headline or resume.summary:
        parts.append(
            '<div class="ja-glass ja-rise" style="margin-bottom:.9rem">'
            '<span class="ja-eyebrow">Headline</span>'
            f'<div class="ja-headline">{esc(resume.headline)}</div>'
            f'<p style="margin:0;color:var(--text-2);font-size:15px;line-height:1.55">{esc(resume.summary)}</p></div>'
        )
    if resume.rewritten_bullets:
        rows = "".join(
            '<div class="ja-change">'
            + (f"<s>{esc(b.original)}</s>" if b.original else "")
            + f"<div>{esc(b.rewritten)}</div></div>"
            for b in resume.rewritten_bullets
        )
        parts.append(f'<div class="ja-glass ja-rise" style="padding:.3rem 0;--i:1">{rows}</div>')
    if resume.skills_to_surface:
        parts.append(f'<div class="ja-section"><span class="ja-eyebrow">Lead with</span>{chips(resume.skills_to_surface, "purple")}</div>')
    if resume.keywords_for_ats:
        parts.append(f'<div class="ja-section"><span class="ja-eyebrow">ATS keywords</span>{chips(resume.keywords_for_ats, "blue")}</div>')
    return "".join(parts)


def timeline(trace: Sequence[str]) -> str:
    def line(text: str) -> str:
        node, sep, rest = text.partition(":")
        return f"<b>{esc(node)}</b>{esc(sep + rest)}" if sep else esc(text)

    items = "".join(
        f"<li><span>{i:02d}</span><span>{line(t)}</span></li>" for i, t in enumerate(trace, 1)
    )
    return f'<div class="ja-glass ja-rise" style="padding:0"><ol class="ja-tl">{items}</ol></div>'


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
def sidebar(settings: Any, thread_id: str | None) -> str:
    def row(k: str, v: Any) -> str:
        return f'<div class="ja-row"><span>{esc(k)}</span><span>{esc(v)}</span></div>'

    thread = f"<h5>Session</h5>{row('Thread', thread_id)}" if thread_id else ""
    return (
        '<div class="ja-side"><span class="ja-brand"><i></i>Job Agent</span>'
        "<h5>Models</h5>"
        + row("Heavy", settings.model_heavy)
        + row("Fast", settings.model_fast)
        + row("Fallback", settings.model_fallback)
        + "<h5>Policy</h5>"
        + row("Advise below", f"{settings.fit_score_threshold:.0f}%")
        + row("Critic bar", f"{settings.critic_pass_threshold:.0f}/10")
        + row("Max revisions", settings.max_revision_cycles)
        + row("Human review", "On" if settings.enable_human_review else "Off")
        + thread
        + "</div>"
    )
