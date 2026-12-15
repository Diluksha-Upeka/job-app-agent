"""Resume re-angling, implemented as a composed subgraph.

Subgraphs matter here for two reasons beyond tidiness: the inner graph gets
its own state schema (so the tailoring steps cannot accidentally clobber the
parent's keys), and it shows up as a collapsible unit in LangGraph Studio and
in streamed output. The parent graph treats it as a single node.
"""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import END, START, StateGraph

from job_agent.llm import ModelTier, structured
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.prompts import TAILOR_HUMAN, TAILOR_SYSTEM
from job_agent.schemas import ResumeBullet, TailoredResume
from job_agent.state import JobAppState

log = get_logger(__name__)

NODE = "resume_tailor"

_prompt = ChatPromptTemplate.from_messages(
    [("system", TAILOR_SYSTEM), ("human", TAILOR_HUMAN)]
)


class TailorState(TypedDict, total=False):
    """Inner state -- intentionally narrow."""

    resume_text: str
    title: str
    company: str
    requirements: str
    matched: str
    draft: TailoredResume
    tailored_resume: TailoredResume
    notes: Annotated[list[str], operator.add]


def _generate(state: TailorState) -> dict:
    chain = _prompt | structured(TailoredResume, tier=ModelTier.HEAVY, creative=True)
    draft: TailoredResume = chain.invoke(
        {
            "title": state.get("title", "the role"),
            "company": state.get("company", "the company"),
            "requirements": state.get("requirements", ""),
            "matched": state.get("matched", ""),
            "resume_text": state.get("resume_text", ""),
        }
    )
    return {"draft": draft, "notes": [f"generated {len(draft.rewritten_bullets)} bullets"]}


def _verify(state: TailorState) -> dict:
    """Deterministic anti-fabrication filter on the generated bullets.

    A rewritten bullet that introduces a number absent from the original is
    the classic resume-tailoring failure, and it is the one that gets a
    candidate caught in an interview. Cheaper and more reliable to catch with
    arithmetic than with another model call.
    """
    draft = state.get("draft")
    if draft is None:
        return {"tailored_resume": TailoredResume()}

    resume_lower = state.get("resume_text", "").lower()
    kept: list[ResumeBullet] = []
    dropped = 0

    for bullet in draft.rewritten_bullets:
        new_numbers = {
            tok.strip("%$,.") for tok in bullet.rewritten.split() if any(c.isdigit() for c in tok)
        }
        old_numbers = {
            tok.strip("%$,.")
            for tok in (bullet.original or "").split()
            if any(c.isdigit() for c in tok)
        }
        invented = {
            n for n in new_numbers - old_numbers if n and n.lower() not in resume_lower
        }
        if invented:
            dropped += 1
            log.warning(
                "dropping tailored bullet with unsupported figures %s", sorted(invented)
            )
            continue
        kept.append(bullet)

    verified = draft.model_copy(update={"rewritten_bullets": kept})
    note = f"verified bullets, dropped {dropped} with unsupported figures"
    emit("tailoring", f"Resume plan ready ({len(kept)} bullets, {dropped} rejected).")
    return {"tailored_resume": verified, "notes": [note]}


def build_tailor_subgraph():
    """Compile the inner graph: generate -> verify."""
    inner = StateGraph(TailorState)
    inner.add_node("generate", _generate)
    inner.add_node("verify", _verify)
    inner.add_edge(START, "generate")
    inner.add_edge("generate", "verify")
    inner.add_edge("verify", END)
    return inner.compile(name="resume_tailor_subgraph")


# Compiled at import, not lazily: compiling resolves TailorState's string
# annotations against this module's globals, which are gone if the module has
# been evicted from sys.modules (Streamlit's file watcher does this on edits).
_subgraph = build_tailor_subgraph()


def tailor_resume(state: JobAppState) -> dict:
    """Parent-graph adapter: project state in, project results out."""
    with node_span(NODE, log):
        spec = state.get("job_spec")
        report = state.get("fit_report")
        if spec is None:
            return {"visited": [NODE]}

        emit("tailoring", "Re-angling your resume at this posting...")

        result = _subgraph.invoke(
            TailorState(
                resume_text=state.get("resume_text", ""),
                title=spec.title,
                company=spec.company,
                requirements="\n".join(
                    f"- [{r.id}] {r.text}" for r in spec.requirements[:12]
                ),
                matched=", ".join(report.matched[:8]) if report else "",
                notes=[],
            )
        )

        tailored: TailoredResume = result.get("tailored_resume", TailoredResume())
        return {
            "tailored_resume": tailored,
            "trace": [f"{NODE}: " + "; ".join(result.get("notes", []))],
            "visited": [NODE],
        }
