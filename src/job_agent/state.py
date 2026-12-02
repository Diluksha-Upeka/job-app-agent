"""Graph state and its reducers.

The reducer annotations are the load-bearing part of this file. When the
`score_requirement` map-workers run concurrently via `Send()`, each returns a
partial update to the *same* key. Without a reducer LangGraph raises
`InvalidUpdateError` on the concurrent write; with `operator.add` the branches
merge into one list.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from job_agent.schemas import (
    CandidateProfile,
    Critique,
    FitReport,
    GapAnalysis,
    HumanDirection,
    JobSpec,
    RequirementAssessment,
    TailoredResume,
)


def merge_assessments(
    left: list[RequirementAssessment],
    right: list[RequirementAssessment],
) -> list[RequirementAssessment]:
    """Fan-in reducer that is idempotent on requirement_id.

    `operator.add` alone would duplicate entries when a superstep is replayed
    from a checkpoint (resume after an interrupt, or a node retry). Keyed
    merging makes the reduction safe to repeat -- a property you want the
    moment checkpointing is switched on.
    """
    merged: dict[str, RequirementAssessment] = {a.requirement_id: a for a in left}
    for a in right:
        merged[a.requirement_id] = a
    return list(merged.values())


def keep_last(left: Any, right: Any) -> Any:
    """Last-write-wins, but never overwrite a real value with None."""
    return left if right is None else right


class JobAppState(TypedDict, total=False):
    """The single source of truth passed between every agent.

    `total=False` means nodes return only the keys they own -- LangGraph merges
    them. No node ever mutates the dict it receives.
    """

    # --- Run metadata ---------------------------------------------------------
    run_id: str
    trace: Annotated[list[str], operator.add]  # append-only audit log

    # --- Raw inputs -----------------------------------------------------------
    job_input: str  # URL or raw JD text
    resume_text: str
    job_source_url: str | None
    raw_job_text: str

    # --- Parsed artifacts (written by the parallel fan-out) -------------------
    job_spec: JobSpec
    candidate: CandidateProfile

    # --- Map-reduce scoring ---------------------------------------------------
    assessments: Annotated[list[RequirementAssessment], merge_assessments]
    fit_report: FitReport
    scoring_waves: int  # bounds the multi-wave scoring loop

    # --- Routing --------------------------------------------------------------
    next_step: str
    routing_rationale: str
    visited: Annotated[list[str], operator.add]

    # --- Downstream artifacts -------------------------------------------------
    gap_analysis: GapAnalysis
    tailored_resume: TailoredResume
    cover_letter: str
    critique: Critique

    # --- Reflection loop control ---------------------------------------------
    revision_count: int
    revision_history: Annotated[list[dict[str, Any]], operator.add]

    # --- Human-in-the-loop ----------------------------------------------------
    human_direction: HumanDirection
    awaiting_human: bool

    # --- Error surface --------------------------------------------------------
    errors: Annotated[list[dict[str, str]], operator.add]
    status: Literal["running", "awaiting_human", "complete", "failed", "abandoned"]


class ScorerTask(TypedDict):
    """Payload handed to one `score_requirement` worker by `Send()`.

    Deliberately *not* the full state: a map worker gets exactly the slice it
    needs, which keeps the per-worker prompt small and the fan-out cheap.
    """

    requirement_id: str
    requirement_text: str
    criticality: str
    category: str
    resume_text: str
    candidate_skills: list[str]
    run_id: str


def initial_state(job_input: str, resume_text: str, run_id: str) -> JobAppState:
    """Build a well-formed starting state."""
    return JobAppState(
        run_id=run_id,
        job_input=job_input,
        resume_text=resume_text,
        trace=[],
        visited=[],
        assessments=[],
        scoring_waves=0,
        revision_count=0,
        revision_history=[],
        errors=[],
        status="running",
        awaiting_human=False,
    )
