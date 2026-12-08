from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq

from src.state import JobAppState

llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0)

PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are a CV-to-job matching expert. Be precise and honest."),
    ("human", """Compare this resume against the job description.

**Job Description:**
{job_description}

**Resume:**
{resume_text}

Return:
1. **Matched Skills** — skills from the JD that the resume demonstrates (list each)
2. **Missing Skills** — skills the JD requires that are absent from the resume (list each)
3. **Fit Score** — a number from 0 to 100 representing overall match
4. Format the fit score on its own line as: FIT_SCORE: <number>"""),
])

chain = PROMPT | llm


def _extract_score(text: str) -> float:
    for line in text.split("\n"):
        if "FIT_SCORE:" in line:
            try:
                return float(line.split("FIT_SCORE:")[1].strip().rstrip("%"))
            except ValueError:
                pass
    return 0.0


def match_cv(state: JobAppState) -> dict:
    result = chain.invoke({
        "job_description": state["job_description"],
        "resume_text": state["resume_text"],
    })
    content = result.content
    score = _extract_score(content)

    matched = []
    missing = []
    section = None
    for line in content.split("\n"):
        lower = line.lower()
        if "matched" in lower:
            section = "matched"
        elif "missing" in lower:
            section = "missing"
        elif line.strip().startswith(("-", "•", "*")) and section:
            skill = line.strip().lstrip("-•* ").strip()
            if skill:
                (matched if section == "matched" else missing).append(skill)

    return {
        "matched_skills": matched,
        "missing_skills": missing,
        "fit_score": score,
    }
