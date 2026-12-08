import httpx
from bs4 import BeautifulSoup
from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq

from src.state import JobAppState

llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0)

PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are a job description parser. Extract the key information from the job posting."),
    ("human", """Parse this job description and extract:
1. Job title
2. Company name
3. Required skills (list)
4. Preferred/nice-to-have skills (list)
5. Years of experience required
6. Key responsibilities (list)

Job description:
{raw_text}

Return a structured summary."""),
])

chain = PROMPT | llm


def _fetch_page(url: str) -> str:
    resp = httpx.get(url, follow_redirects=True, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return soup.get_text(separator="\n", strip=True)[:8000]


def parse_job_description(state: JobAppState) -> dict:
    job_url = state["job_url"]
    if job_url.startswith("http"):
        raw_text = _fetch_page(job_url)
    else:
        raw_text = job_url

    result = chain.invoke({"raw_text": raw_text})
    return {"job_description": result.content}
