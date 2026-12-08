from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq

from src.state import JobAppState

llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0.7)

PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are an expert cover letter writer. Write concise, compelling cover letters that:
- Open with a hook, not "I am writing to apply"
- Map the candidate's strengths directly to the job's needs
- Acknowledge gaps honestly but frame them as growth areas
- Sound human, not robotic
- Stay under 350 words"""),
    ("human", """Write a cover letter for this application.

**Job Description:**
{job_description}

**Resume:**
{resume_text}

**Matched Skills:** {matched_skills}
**Key Gaps:** {gap_analysis}

Write the cover letter now."""),
])

chain = PROMPT | llm


def write_cover_letter(state: JobAppState) -> dict:
    result = chain.invoke({
        "job_description": state["job_description"],
        "resume_text": state["resume_text"],
        "matched_skills": ", ".join(state.get("matched_skills", [])),
        "gap_analysis": state.get("gap_analysis", "No significant gaps identified."),
    })
    return {"cover_letter": result.content}
