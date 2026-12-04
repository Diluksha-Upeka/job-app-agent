"""Parse the posting into a `JobSpec` with atomic requirements.

Runs concurrently with `resume_parser` -- they share no inputs, so there is no
reason to serialise two multi-second LLM calls.
"""

from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate

from job_agent.llm import ModelTier, structured
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.prompts import JD_PARSER_HUMAN, JD_PARSER_SYSTEM
from job_agent.schemas import JobSpec
from job_agent.state import JobAppState

log = get_logger(__name__)

NODE = "jd_parser"

_prompt = ChatPromptTemplate.from_messages(
    [("system", JD_PARSER_SYSTEM), ("human", JD_PARSER_HUMAN)]
)


def parse_job_description(state: JobAppState) -> dict:
    with node_span(NODE, log):
        raw = state.get("raw_job_text", "")
        if not raw:
            return {"visited": [NODE]}

        emit("parsing", "Extracting requirements from the posting...")
        chain = _prompt | structured(JobSpec, tier=ModelTier.HEAVY)
        spec: JobSpec = chain.invoke({"raw_text": raw})

        emit(
            "parsing",
            f"Found {len(spec.requirements)} requirements "
            f"({len(spec.must_haves)} must-have) for {spec.title} at {spec.company}.",
            requirements=len(spec.requirements),
            must_haves=len(spec.must_haves),
        )
        return {
            "job_spec": spec,
            "trace": [
                f"{NODE}: {spec.title} @ {spec.company}, "
                f"{len(spec.requirements)} requirements"
            ],
            "visited": [NODE],
        }
