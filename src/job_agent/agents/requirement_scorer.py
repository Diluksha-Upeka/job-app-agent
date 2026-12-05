"""The map step: one LLM worker per job requirement.

Why fan out at all? Asking one model to grade twelve requirements in a single
call reliably produces lazy, correlated answers -- it anchors on an overall
impression and backfills the individual ratings. One focused call per
requirement is better calibrated, parallelises across the network, and lets a
single bad generation be retried in isolation instead of poisoning the whole
assessment.

The cost of that is call volume, which is why these workers run on the FAST
model tier behind the shared rate limiter.
"""

from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate
from langgraph.types import Send

from job_agent.config import get_settings
from job_agent.llm import ModelTier, structured
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.prompts import SCORER_HUMAN, SCORER_SYSTEM
from job_agent.schemas import Criticality, EvidenceStrength, RequirementAssessment
from job_agent.state import JobAppState, ScorerTask

log = get_logger(__name__)

NODE = "score_requirement"

_prompt = ChatPromptTemplate.from_messages(
    [("system", SCORER_SYSTEM), ("human", SCORER_HUMAN)]
)


def dispatch_scorers(state: JobAppState) -> list[Send]:
    """Conditional-edge function returning one `Send` per requirement.

    Returning `Send` objects rather than node names is what makes the fan-out
    *dynamic*: the width is decided at runtime from the parsed posting, so a
    3-requirement job spawns 3 workers and a 15-requirement job spawns 15.
    """
    settings = get_settings()
    spec = state.get("job_spec")
    if spec is None or not spec.requirements:
        return []

    already = {a.requirement_id for a in state.get("assessments", [])}

    # Must-haves first, so that if the cap truncates we drop nice-to-haves.
    ordered = sorted(
        spec.requirements,
        key=lambda r: 0 if r.criticality is Criticality.MUST_HAVE else 1,
    )
    pending = [r for r in ordered if r.id not in already][
        : settings.max_concurrent_scorers
    ]

    if not pending:
        return []

    resume_text = state.get("resume_text", "")
    candidate = state.get("candidate")
    skills = candidate.skills if candidate else []
    run_id = state.get("run_id", "-")

    emit(
        "scoring",
        f"Scoring {len(pending)} requirements in parallel...",
        count=len(pending),
    )

    return [
        Send(
            NODE,
            ScorerTask(
                requirement_id=r.id,
                requirement_text=r.text,
                criticality=str(r.criticality),
                category=r.category,
                resume_text=resume_text,
                candidate_skills=skills,
                run_id=run_id,
            ),
        )
        for r in pending
    ]


def score_requirement(task: ScorerTask) -> dict:
    """One map worker.

    Note the input type: this node receives a `ScorerTask`, not `JobAppState`.
    Its return value is merged back into the shared state's `assessments` key
    by that key's reducer.
    """
    requirement_id = task["requirement_id"]
    with node_span(f"{NODE}[{requirement_id}]", log):
        chain = _prompt | structured(RequirementAssessment, tier=ModelTier.FAST)
        try:
            assessment: RequirementAssessment = chain.invoke(
                {
                    "requirement_text": task["requirement_text"],
                    "criticality": task["criticality"],
                    "category": task["category"],
                    "resume_text": task["resume_text"],
                    "candidate_skills": ", ".join(task["candidate_skills"]) or "none listed",
                }
            )
        except Exception as exc:
            # One failed worker must not fail the run. Degrade to an explicit
            # low-confidence "none" so the aggregate stays computable and the
            # failure is visible in the report rather than silently absent.
            log.warning("scorer failed for %s: %s", requirement_id, exc)
            return {
                "assessments": [
                    RequirementAssessment(
                        requirement_id=requirement_id,
                        requirement_text=task["requirement_text"],
                        criticality=Criticality(task["criticality"]),
                        strength=EvidenceStrength.NONE,
                        confidence=0.0,
                        reasoning=f"Scoring failed: {type(exc).__name__}",
                    )
                ],
                "errors": [
                    {"node": f"{NODE}[{requirement_id}]", "error": str(exc)[:300]}
                ],
            }

        # The model is asked only for the judgement; identity fields are
        # authoritative from the task to prevent id drift.
        assessment.requirement_id = requirement_id
        assessment.requirement_text = task["requirement_text"]
        assessment.criticality = Criticality(task["criticality"])

        return {"assessments": [assessment]}
