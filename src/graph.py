from langgraph.graph import StateGraph, END

from src.state import JobAppState
from src.agents import (
    parse_job_description,
    match_cv,
    analyze_gaps,
    write_cover_letter,
)


def build_graph() -> StateGraph:
    graph = StateGraph(JobAppState)

    graph.add_node("jd_parser", parse_job_description)
    graph.add_node("cv_matcher", match_cv)
    graph.add_node("gap_analyzer", analyze_gaps)
    graph.add_node("cover_letter_writer", write_cover_letter)

    graph.set_entry_point("jd_parser")
    graph.add_edge("jd_parser", "cv_matcher")
    graph.add_edge("cv_matcher", "gap_analyzer")
    graph.add_edge("gap_analyzer", "cover_letter_writer")
    graph.add_edge("cover_letter_writer", END)

    return graph.compile()


app = build_graph()
