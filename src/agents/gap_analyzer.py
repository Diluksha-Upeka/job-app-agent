from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq

from src.state import JobAppState

llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0)

PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are a career gap analyst. Give actionable, specific advice."),
    ("human", """The candidate has these skill gaps for a role they want:

**Missing Skills:** {missing_skills}
**Matched Skills:** {matched_skills}
**Fit Score:** {fit_score}%

For each missing skill, provide:
1. How critical it is for the role (high/medium/low)
2. One concrete action to close the gap in under 2 weeks (a course, a project, a certification)
3. How to frame existing experience to partially cover the gap

End with a 2-sentence overall assessment."""),
])

chain = PROMPT | llm


def analyze_gaps(state: JobAppState) -> dict:
    result = chain.invoke({
        "missing_skills": ", ".join(state.get("missing_skills", [])),
        "matched_skills": ", ".join(state.get("matched_skills", [])),
        "fit_score": state.get("fit_score", 0),
    })
    return {"gap_analysis": result.content}
