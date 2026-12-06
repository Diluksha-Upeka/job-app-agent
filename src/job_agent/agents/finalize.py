"""Terminal node: mark the run complete and persist a history entry."""


from langchain_core.runnables import RunnableConfig
from langgraph.store.base import BaseStore

from job_agent.memory import record_application
from job_agent.observability import get_logger, node_span
from job_agent.progress import emit
from job_agent.state import JobAppState

log = get_logger(__name__)

NODE = "finalize"


def finalize(
    state: JobAppState,
    config: RunnableConfig | None = None,
    *,
    store: BaseStore | None = None,
) -> dict:
    with node_span(NODE, log):
        report = state.get("fit_report")
        spec = state.get("job_spec")
        user_id = ((config or {}).get("configurable") or {}).get("user_id", "anonymous")

        produced = [
            name
            for name, key in (
                ("fit_report", "fit_report"),
                ("gap_analysis", "gap_analysis"),
                ("tailored_resume", "tailored_resume"),
                ("cover_letter", "cover_letter"),
            )
            if state.get(key)
        ]

        summary = {
            "user_id": user_id,
            "run_id": state.get("run_id", "-"),
            "title": spec.title if spec else None,
            "company": spec.company if spec else None,
            "fit_score": report.fit_score if report else None,
            "verdict": report.verdict.value if report else None,
            "artifacts": produced,
            "revisions": state.get("revision_count", 0),
            "errors": len(state.get("errors", [])),
        }
        record_application(store, user_id, state.get("run_id", "-"), summary)

        # A run that intake rejected, or that recorded fatal errors, must not
        # be reported as complete just because it reached the terminal node.
        failed = state.get("status") == "failed"
        status = "failed" if failed else "complete"

        emit(
            "finalizing",
            "Could not complete this run." if failed else "Done.",
            artifacts=produced,
            status=status,
        )
        return {
            "status": status,
            "trace": [f"{NODE}: produced {', '.join(produced) or 'nothing'}"],
            "visited": [NODE],
        }
