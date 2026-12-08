from typing import TypedDict


class JobAppState(TypedDict, total=False):
    job_url: str
    job_description: str
    resume_text: str
    matched_skills: list[str]
    missing_skills: list[str]
    fit_score: float
    gap_analysis: str
    cover_letter: str
