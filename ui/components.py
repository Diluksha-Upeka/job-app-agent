"""Pure HTML builders for the Streamlit app.

Every builder returns a string for `st.html`. Model output and fetched job
postings are untrusted, so all interpolated text goes through `esc()`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from html import escape
from typing import Any

VERDICTS = {
    "strong_apply": ("Strong apply", "#34D399"),
    "apply": ("Apply", "#60A5FA"),
    "stretch": ("Stretch", "#FBBF24"),
    "skip": ("Skip", "#F87171"),
}
STRENGTHS = {
    "strong": ("Strong", "#34D399"),
    "partial": ("Partial", "#FBBF24"),
    "none": ("No evidence", "#F87171"),
}

STAGES = ("Intake", "Parse", "Score", "Route", "Review", "Write", "Critique", "Finalize")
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


# --------------------------------------------------------------------------- #
# Layout primitives
# --------------------------------------------------------------------------- #
def hero(thread_id: str | None, *, compact: bool = False) -> str:
    status = f"thread {esc(thread_id)}" if thread_id else "LangGraph · Groq · ready"
    if compact:
        return (
            '<div class="ja-hero is-compact"><div class="ja-title">Apply with <em>evidence</em>.</div>'
            f'<span class="ja-pill"><i></i>{status}</span></div>'
        )
    return (
        '<div class="ja-hero">'
        f'<span class="ja-pill"><i></i>{status}</span>'
        '<div class="ja-title">Apply with <em>evidence</em>,<br>not optimism.</div>'
        '<div class="ja-sub">A team of agents scores you against every requirement, '
        "quotes your resume for each claim, and only writes the letter once a critic "
        "signs off on it.</div></div>"
    )


def label(number: str, text: str, hint: str = "") -> str:
    hint_html = f'<div class="ja-hint">{esc(hint)}</div>' if hint else ""
    return (
        f'<div><div class="ja-label"><b>{esc(number)}</b><span>{esc(text)}</span></div>'
        f"{hint_html}</div>"
    )


def chips(items: Iterable[str], tone: str = "") -> str:
    cls = f"ja-chip is-{tone}" if tone else "ja-chip"
    return '<div class="ja-chips">' + "".join(
        f'<span class="{cls}">{esc(i)}</span>' for i in items
    ) + "</div>"


def empty(text: str) -> str:
    return f'<div class="ja-empty">{esc(text)}</div>'


def error(text: str) -> str:
    return f'<div class="ja-card ja-error">{esc(text)}</div>'


def bar(value: float, colour: str | None = None) -> str:
    style = f"width:{pct(value):.0f}%" + (f";--c:{colour}" if colour else "")
    return f'<div class="ja-bar"><i style="{style}"></i></div>'


# --------------------------------------------------------------------------- #
# Live pipeline
# --------------------------------------------------------------------------- #
def pipeline(events: Sequence[Mapping[str, Any]], *, running: bool) -> str:
    visited = {PHASE_TO_STAGE.get(e.get("phase", ""), 0) for e in events}
    current = max(visited, default=-1)

    steps = []
    for i, name in enumerate(STAGES):
        if i == current and running:
            state = "active"
        elif i in visited:
            state = "done"
        elif i < current:
            state = "skipped"
        else:
            state = "pending"
        steps.append(
            f'<div class="ja-step is-{state}"><div class="ja-dot"></div>'
            f'<div class="ja-step-label">{name}</div></div>'
        )

    lines = "".join(
        f'<div><time>+{float(e.get("t", 0)):.1f}s</time>'
        f'<em>{esc(e.get("phase", ""))}</em><span>{esc(e.get("message", ""))}</span></div>'
        for e in events[-6:]
    )
    if running:
        head = "Agents working"
    else:
        head = "Waiting for your direction" if current == 4 else "Pipeline complete"
    live = "ja-live" if running else "ja-live is-idle"
    return (
        '<div class="ja-card">'
        f'<div class="ja-run-head"><span class="{live}"></span>{head}'
        f'<span class="ja-muted ja-mono" style="font-weight:400;font-size:.78rem">'
        f"· {len(events)} events</span></div>"
        f'<div class="ja-pipe">{"".join(steps)}</div>'
        f'<div class="ja-log">{lines or "<div>Starting…</div>"}</div></div>'
    )


# --------------------------------------------------------------------------- #
# Scorecard
# --------------------------------------------------------------------------- #
def scorecard(report: Mapping[str, Any], title: str, company: str) -> str:
    verdict_label, colour = VERDICTS.get(val(report["verdict"]), ("—", "#8A90A2"))
    fit = pct(report["fit_score"])
    # CSS conic ring, not SVG: st.html's sanitizer strips inline SVG.
    ring = (
        f'<div class="ja-ring" style="--c:{colour};--p:{fit:.1f}">'
        f'<div class="ja-ring-val"><strong>{fit:.0f}<small>%</small></strong>'
        "<span>fit score</span></div></div>"
    )

    def stat(name: str, value: float, c: str | None = None) -> str:
        return (
            f'<div class="ja-stat"><span class="ja-eyebrow">{name}</span>'
            f"<b>{pct(value):.0f}%</b>{bar(value, c)}</div>"
        )

    stats = (
        stat("Must-have", report["must_have_coverage"])
        + stat("Nice-to-have", report["nice_to_have_coverage"])
        + stat("Overall", fit, colour)
    )
    return (
        f'<div class="ja-card"><div class="ja-score">{ring}<div>'
        f'<span class="ja-eyebrow">{esc(company)}</span>'
        f'<div class="ja-role">{esc(title)}</div>'
        f'<span class="ja-verdict" style="--c:{colour}">{verdict_label}</span>'
        f'<div class="ja-stats">{stats}</div></div></div></div>'
    )


def blocking_gaps(gaps: Sequence[str]) -> str:
    return (
        '<div class="ja-card ja-alert"><h4>Unmet must-haves</h4>'
        "<p>These are what a recruiter screen filters on.</p>"
        f"{chips(gaps, 'red')}</div>"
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
    counts = {k: sum(val(a.strength) == k for a in assessments) for k in STRENGTHS}
    summary = '<div class="ja-summary">' + "".join(
        f'<span style="--c:{STRENGTHS[k][1]}">{counts[k]} {STRENGTHS[k][0].lower()}</span>'
        for k in STRENGTHS
    ) + "</div>"

    cards = []
    for a in ranked:
        name, colour = STRENGTHS.get(val(a.strength), ("?", "#8A90A2"))
        must = val(a.criticality) == "must_have"
        tag = '<span class="ja-chip is-violet">must-have</span>' if must else '<span class="ja-chip">nice-to-have</span>'
        quote = (
            f'<blockquote class="ja-quote">{esc(a.evidence)}</blockquote>'
            if a.evidence
            else '<div class="ja-none">No supporting evidence found in the resume.</div>'
        )
        reason = f'<div class="ja-reason">{esc(a.reasoning)}</div>' if a.reasoning else ""
        cards.append(
            f'<div class="ja-ev" style="--c:{colour}"><div class="ja-ev-top">'
            f'<span class="ja-badge">{name}</span>{tag}'
            f'<span class="ja-conf">{bar(a.confidence * 100, colour)}{a.confidence:.0%}</span></div>'
            f'<div class="ja-ev-req">{esc(a.requirement_text or a.requirement_id)}</div>'
            f"{quote}{reason}</div>"
        )
    return summary + f'<div class="ja-grid">{"".join(cards)}</div>'


def gap_plan(gaps: Any) -> str:
    verdict_label, colour = VERDICTS.get(val(gaps.recommended_verdict), ("—", "#8A90A2"))
    head = (
        '<div class="ja-card" style="margin-bottom:.9rem">'
        '<span class="ja-eyebrow">Recommendation</span>'
        f'<div style="margin:.6rem 0 .8rem"><span class="ja-verdict" style="--c:{colour}">{verdict_label}</span></div>'
        f'<p style="margin:0;color:#CFD3DE;line-height:1.65">{esc(gaps.overall_assessment)}</p></div>'
    )
    cards = []
    for remedy in gaps.remedies:
        must = val(remedy.criticality) == "must_have"
        tag = '<span class="ja-chip is-red">must-have</span>' if must else '<span class="ja-chip">nice-to-have</span>'
        reframe = (
            f"<dt>Reframe</dt><dd>{esc(remedy.reframing)}</dd>" if remedy.reframing else ""
        )
        cards.append(
            f'<div class="ja-card ja-gap"><h4>{esc(remedy.gap)} {tag}</h4>'
            f'<dl class="ja-kv"><dt>Two weeks</dt><dd>{esc(remedy.two_week_action)}</dd>{reframe}</dl></div>'
        )
    return head + f'<div class="ja-grid">{"".join(cards)}</div>'


def letter(text: str) -> str:
    return f'<div class="ja-paper">{esc(text)}</div>'


def critic(critique: Any, revisions: int) -> str:
    outcome = "approved" if critique.approved else "shipped at revision cap"
    dims = "".join(
        f'<div class="ja-dim"><div class="ja-dim-head"><span>{esc(d.name)}</span>'
        f"<span>{d.score:.0f}/10</span></div>{bar(d.score * 10)}"
        + (f"<p>{esc(d.issue)}</p>" if d.issue and d.score < 8 else "")
        + "</div>"
        for d in critique.dimensions
    )
    fixes = ""
    if critique.required_fixes and not critique.approved:
        fixes = '<ul class="ja-fixes">' + "".join(
            f"<li>{esc(f)}</li>" for f in critique.required_fixes
        ) + "</ul>"
    return (
        '<div class="ja-card"><span class="ja-eyebrow">Critic</span>'
        f'<div class="ja-critic-score"><b>{critique.overall_score:.1f}</b><span>/ 10</span></div>'
        f'<div class="ja-mono ja-muted" style="font-size:.74rem">{revisions} revision(s) · {outcome}</div>'
        f"{dims}{fixes}</div>"
    )


def tailored(resume: Any) -> str:
    parts = []
    if resume.headline or resume.summary:
        parts.append(
            '<div class="ja-card" style="margin-bottom:1rem"><span class="ja-eyebrow">Suggested headline</span>'
            f'<div class="ja-headline">{esc(resume.headline)}</div>'
            f'<p style="margin:0;color:#CFD3DE;line-height:1.65">{esc(resume.summary)}</p></div>'
        )
    for b in resume.rewritten_bullets:
        was = esc(b.original) if b.original else '<span style="color:var(--faint)">new bullet</span>'
        parts.append(
            '<div class="ja-diff">'
            f'<div class="ja-was"><span class="ja-eyebrow">Before</span>{was}</div>'
            f'<div class="ja-now"><span class="ja-eyebrow">After</span>{esc(b.rewritten)}</div></div>'
        )
    if resume.skills_to_surface:
        parts.append('<div style="margin-top:1.2rem"><span class="ja-eyebrow">Surface these skills</span>'
                     f'<div style="margin-top:.6rem">{chips(resume.skills_to_surface, "violet")}</div></div>')
    if resume.keywords_for_ats:
        parts.append('<div style="margin-top:1.2rem"><span class="ja-eyebrow">ATS keywords</span>'
                     f'<div style="margin-top:.6rem">{chips(resume.keywords_for_ats, "cyan")}</div></div>')
    return "".join(parts)


def timeline(trace: Sequence[str]) -> str:
    items = "".join(f"<li><b>{i:02d}</b><span>{esc(line)}</span></li>" for i, line in enumerate(trace, 1))
    return f'<ol class="ja-tl">{items}</ol>'


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
def sidebar(settings: Any, thread_id: str | None) -> str:
    def row(k: str, v: Any) -> str:
        return f'<div class="ja-row"><span>{esc(k)}</span><span>{esc(v)}</span></div>'

    thread = f"<h5>Session</h5>{row('thread', thread_id)}" if thread_id else ""
    return (
        '<div class="ja-side"><div class="ja-brand"><i></i>Job Agent</div>'
        "<h5>Models</h5>"
        + row("heavy", settings.model_heavy)
        + row("fast", settings.model_fast)
        + row("fallback", settings.model_fallback)
        + "<h5>Policy</h5>"
        + row("advise below", f"{settings.fit_score_threshold:.0f}%")
        + row("critic passes at", f"{settings.critic_pass_threshold:.0f}/10")
        + row("max revisions", settings.max_revision_cycles)
        + row("human review", "on" if settings.enable_human_review else "off")
        + thread
        + "</div>"
    )
