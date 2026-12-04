"""Parse the resume into a `CandidateProfile`.

Consults the long-term store first: an unchanged resume never needs parsing
twice, even across different job applications in different threads.
"""


from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableConfig
from langgraph.store.base import BaseStore

from job_agent.llm import ModelTier, structured
from job_agent.memory import load_cached_profile, save_profile
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.prompts import RESUME_PARSER_HUMAN, RESUME_PARSER_SYSTEM
from job_agent.schemas import CandidateProfile
from job_agent.state import JobAppState

log = get_logger(__name__)

NODE = "resume_parser"

_prompt = ChatPromptTemplate.from_messages(
    [("system", RESUME_PARSER_SYSTEM), ("human", RESUME_PARSER_HUMAN)]
)


def parse_resume(
    state: JobAppState,
    config: RunnableConfig | None = None,
    *,
    store: BaseStore | None = None,
) -> dict:
    with node_span(NODE, log):
        resume_text = state.get("resume_text", "")
        if not resume_text:
            return {"visited": [NODE]}

        user_id = ((config or {}).get("configurable") or {}).get("user_id", "anonymous")

        if (cached := load_cached_profile(store, user_id, resume_text)) is not None:
            emit("parsing", "Reusing your previously parsed resume profile.", cached=True)
            return {
                "candidate": cached,
                "trace": [f"{NODE}: cache hit"],
                "visited": [NODE],
            }

        emit("parsing", "Parsing your resume...")
        chain = _prompt | structured(CandidateProfile, tier=ModelTier.HEAVY)
        profile: CandidateProfile = chain.invoke({"resume_text": resume_text})

        save_profile(store, user_id, resume_text, profile)
        emit(
            "parsing",
            f"Resume parsed: {len(profile.skills)} skills, "
            f"{len(profile.experience)} roles.",
            skills=len(profile.skills),
        )
        return {
            "candidate": profile,
            "trace": [f"{NODE}: {len(profile.skills)} skills parsed"],
            "visited": [NODE],
        }
