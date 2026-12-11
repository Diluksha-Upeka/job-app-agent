"""Fetching and resume ingestion -- the failure modes real users hit."""

from __future__ import annotations

import httpx
import pytest

from job_agent.tools.jd_fetch import JobFetchError, fetch_job_text
from job_agent.tools.resume_io import ResumeReadError, extract_resume_text

JSON_LD_PAGE = """
<html><head>
<script type="application/ld+json">
{"@type": "JobPosting", "title": "Staff Engineer",
 "hiringOrganization": {"name": "Acme"},
 "description": "<p>We need 5 years of Go.</p><ul><li>gRPC</li></ul>PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING PADDING"}
</script>
</head><body><nav>menu</nav><p>irrelevant chrome</p></body></html>
"""

MAIN_CONTENT_PAGE = (
    "<html><body><nav>navigation junk</nav><main>"
    + "We are hiring a Rust engineer. " * 40
    + "</main><footer>footer junk</footer></body></html>"
)


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_pasted_text_passes_through():
    result = fetch_job_text("Senior Engineer. " * 40)
    assert result.method == "raw_text"
    assert result.source_url is None


def test_empty_input_is_rejected():
    with pytest.raises(JobFetchError, match="No job description"):
        fetch_job_text("   ")


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs/view/123",
        "https://uk.indeed.com/viewjob?jk=abc",
        "https://www.glassdoor.com/job-listing/x",
    ],
)
def test_known_bot_blocking_sites_fail_fast_with_advice(url):
    """Better a useful message now than a 15s timeout and a useless parse."""
    with pytest.raises(JobFetchError, match="paste"):
        fetch_job_text(url)


def test_json_ld_is_preferred_over_scraping():
    client = _client(lambda r: httpx.Response(200, text=JSON_LD_PAGE))
    result = fetch_job_text("https://jobs.example.com/1", client=client)
    assert result.method == "json_ld"
    assert "Staff Engineer" in result.text
    assert "Acme" in result.text
    assert "irrelevant chrome" not in result.text


def test_main_content_heuristic_strips_chrome():
    client = _client(lambda r: httpx.Response(200, text=MAIN_CONTENT_PAGE))
    result = fetch_job_text("https://jobs.example.com/2", client=client)
    assert result.method == "main_content"
    assert "navigation junk" not in result.text
    assert "footer junk" not in result.text


@pytest.mark.parametrize(
    ("status", "meaning"),
    [
        (404, "wasn't found"),
        (410, "wasn't found"),
        (403, "refused"),
        (429, "refused"),
        (503, "had an error"),
        (418, "returned HTTP 418"),
    ],
)
def test_http_error_message_matches_the_status(status, meaning):
    client = _client(lambda r: httpx.Response(status, text="nope"))
    with pytest.raises(JobFetchError, match=meaning) as info:
        fetch_job_text("https://jobs.example.com/3", client=client)
    assert str(status) in str(info.value)
    assert "paste" in str(info.value).lower()


def test_not_found_is_not_blamed_on_bot_blocking():
    client = _client(lambda r: httpx.Response(404, text="gone"))
    with pytest.raises(JobFetchError) as info:
        fetch_job_text("https://jobs.example.com/3", client=client)
    assert "block" not in str(info.value)


def test_timeout_becomes_actionable_message():
    def handler(request):
        raise httpx.TimeoutException("too slow", request=request)

    with pytest.raises(JobFetchError, match="timed out"):
        fetch_job_text("https://jobs.example.com/4", client=_client(handler))


def test_javascript_only_page_is_detected():
    client = _client(lambda r: httpx.Response(200, text="<html><body><div id='root'></div></body></html>"))
    with pytest.raises(JobFetchError, match="JavaScript"):
        fetch_job_text("https://jobs.example.com/5", client=client)


def test_fetched_text_is_truncated_to_budget():
    huge = "<html><body><main>" + ("word " * 50_000) + "</main></body></html>"
    client = _client(lambda r: httpx.Response(200, text=huge))
    result = fetch_job_text("https://jobs.example.com/6", client=client)
    assert len(result.text) <= 12_000


def test_pasted_resume_wins_over_upload():
    text = extract_resume_text(pasted="a" * 200, file_bytes=b"b" * 200, filename="r.txt")
    assert text.startswith("a")


def test_short_resume_is_rejected():
    with pytest.raises(ResumeReadError, match="characters"):
        extract_resume_text(pasted="too short")


def test_unsupported_format_is_rejected():
    with pytest.raises(ResumeReadError, match="Unsupported"):
        extract_resume_text(file_bytes=b"x" * 500, filename="resume.docx")


def test_pdf_hyphenation_is_repaired():
    text = extract_resume_text(pasted="Engi-\nneering experience. " + "x" * 200)
    assert "Engineering" in text
