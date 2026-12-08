# Job Application Agent

A multi-agent system that reads a job posting and a resume, scores the fit against
each requirement with traceable evidence, and produces either a gap-closing plan or
a cover letter it has already critiqued and revised.

Built on **LangGraph 1.2** and **Groq**. The interesting part is not the use case —
it is the graph: dynamic map-reduce fan-out, an LLM supervisor whose decisions are
bounded by deterministic guardrails, durable human-in-the-loop interrupts, and a
bounded reflection loop.

---

## Topology

```mermaid
graph TD;
	__start__([__start__]):::first
	intake(intake)
	jd_parser(jd_parser)
	resume_parser(resume_parser)
	scoring_gate(scoring_gate)
	score_requirement(score_requirement)
	fit_scorer(fit_scorer<hr/><small><em>defer = True</em></small>)
	supervisor(supervisor)
	advisor(advisor)
	resume_tailor(resume_tailor)
	human_review(human_review)
	cover_letter_writer(cover_letter_writer)
	critic(critic)
	finalize(finalize)
	__end__([__end__]):::last
	__start__ --> intake;
	intake -.-> jd_parser;
	intake -.-> resume_parser;
	intake -.-> finalize;
	jd_parser --> scoring_gate;
	resume_parser --> scoring_gate;
	scoring_gate -.-> score_requirement;
	scoring_gate -.-> fit_scorer;
	score_requirement --> fit_scorer;
	fit_scorer --> supervisor;
	supervisor -.-> scoring_gate;
	supervisor -.-> advisor;
	supervisor -.-> resume_tailor;
	supervisor -.-> human_review;
	supervisor -.-> finalize;
	advisor --> supervisor;
	resume_tailor --> supervisor;
	human_review -.-> cover_letter_writer;
	human_review -.-> finalize;
	cover_letter_writer --> critic;
	critic -.-> cover_letter_writer;
	critic -.-> finalize;
	finalize --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

Dotted edges are conditional or `Command`-driven. `GET /graph` returns this diagram
from the live compiled graph, so it cannot drift from the code.

---

## What each agent does

| Node | Role | Model tier |
|---|---|---|
| `intake` | Fetches and normalises the posting; rejects bad input before any tokens are spent | none |
| `jd_parser` | Splits the posting into atomic, individually-assessable requirements | heavy |
| `resume_parser` | Extracts a structured candidate profile; reuses a cached one when the resume is unchanged | heavy |
| `score_requirement` | **One worker per requirement.** Rates evidence `strong` / `partial` / `none` and must quote the resume | fast |
| `fit_scorer` | Deterministic weighted aggregation — **no LLM** | none |
| `supervisor` | Chooses the next step and returns `Command(goto=…)`, bounded by guardrails | fast |
| `advisor` | The weak-fit branch: a gap plan instead of a cover letter | heavy |
| `resume_tailor` | **Subgraph** (generate → verify) that re-angles the resume and strips fabricated figures | heavy |
| `human_review` | `interrupt()` — suspends the run for the user's direction | none |
| `cover_letter_writer` | Writes the first draft and every critic-driven revision | heavy |
| `critic` | Scores the draft against the evidence bundle and demands specific fixes | heavy |
| `finalize` | Records the run and its artifacts | none |

---

## The LangGraph features this exercises

### Dynamic map-reduce with `Send()`

The scoring fan-out width is decided at runtime from the parsed posting — a
3-requirement job spawns 3 workers, a 15-requirement job spawns 15.

```python
# src/job_agent/agents/requirement_scorer.py
return [Send("score_requirement", ScorerTask(...)) for r in pending]
```

Asking one model to grade twelve requirements in one call produces lazy, correlated
answers: it anchors on an overall impression and backfills the individual ratings.
One focused call per requirement is better calibrated, parallelises across the
network, and lets a single bad generation be retried in isolation.

Workers receive a narrow `ScorerTask`, not the whole state, which keeps each prompt
small.

### Reducers that are safe to replay

Concurrent workers all write the same state key. `operator.add` would duplicate
entries when a superstep replays from a checkpoint — which happens on every resume
after an interrupt — so the reducer merges on `requirement_id` instead:

```python
# src/job_agent/state.py
assessments: Annotated[list[RequirementAssessment], merge_assessments]
```

### A supervisor that cannot go off the rails

`supervise()` returns `Command(goto=…, update=…)`, carrying the routing decision and
the state update together. But the model's choice is **bounded, not trusted**:
`_guardrails()` computes the legally reachable steps from the current state, and the
model is told which ones they are. An answer outside that set is discarded and
replaced by the deterministic default.

That gives three properties worth having in production: scoring can never be
skipped, no branch can run twice, and a human's rejection is always honoured.
`_guardrails()` is a pure function, so the entire routing policy is unit-tested
without an API key.

### Durable human-in-the-loop

`human_review` calls `interrupt()` after the fit score exists — the point at which
the user's input is actually worth asking for, rather than a form they fill in blind.
The run is persisted to SQLite, so the process can exit entirely and resume later:

```python
graph.invoke(state, config)                       # suspends at human_review
# ... process restarts, hours pass ...
graph.invoke(Command(resume=direction), config)   # continues from the interrupt
```

### A bounded reflection loop

`cover_letter_writer ⇄ critic` is a real cycle in the graph. The critic sees the same
evidence bundle as the writer and nothing else, so its main job is flagging claims
the evidence does not support. A separate critic beats self-review because the writer
is primed to defend what it just produced.

The loop terminates on approval **or** `max_revision_cycles`, whichever comes first.
An unbounded reflection loop is how a graph runs up an unbounded bill.

### Other production concerns

| Concern | Where |
|---|---|
| Structured output at every LLM boundary | `schemas.py` — nothing parses model prose |
| Multi-wave scoring | the fan-out cap limits concurrency per wave; the supervisor loops until every requirement is assessed |
| Tiered models | `llm.py` — `FAST` for routing and the fan-out, `HEAVY` for reasoning |
| Shared rate limiter | one `InMemoryRateLimiter` across all clients, so fan-out self-throttles |
| Provider fallback | `with_fallbacks` on every client |
| Narrow retries | `RetryPolicy(retry_on=(ValidationError, httpx.HTTPError, …))` |
| Node caching | `CachePolicy(ttl=3600)` on the JD parse |
| Deferred fan-in | `defer=True` on `fit_scorer` |
| Subgraph composition | `resume_tailor` has its own state schema |
| Long-term memory | `memory.py` — profiles cached across threads by resume fingerprint |
| Progress streaming | `get_stream_writer()` → SSE → UI |
| Checkpoint hardening | `serde.py` — explicit msgpack allowlist, not permissive deserialization |
| Structured logging | `observability.py` — JSON lines, run/node correlation |

### Two things that only surfaced against the real provider

Both of these passed every offline test and still broke live, which is the
argument for smoke-testing against the actual API rather than a mock alone.

**Groq validates tool arguments server-side, and more strictly than Pydantic.**
Models routinely emit `"projects": null` for an empty list. Against a plain
`list[str]` schema Groq rejects the whole call with a 400 *before the response
reaches your process*, so the run dies — intermittently, since whether the model
emits `null` or `[]` varies per call. The fix is to make the contract match what
models actually produce:

```python
# src/job_agent/schemas.py
NullableList = Annotated[list[T] | None, BeforeValidator(_coerce_none_to_empty)]
projects: NullableList[str] = Field(default_factory=list)
```

**That same failure is a generation error wearing a 400.** The identical request
usually succeeds on retry, so `_should_retry` retries a `tool_use_failed` 400
while still failing fast on every other 400 — a blanket "retry all 400s" would
burn three calls on a bad API key:

```python
# src/job_agent/graphs/main_graph.py
if status == 400:
    body = str(getattr(exc, "body", "") or exc)
    return "tool_use_failed" in body or "did not match schema" in body
```

---

## Grounding and honesty

The system is built so that claims are traceable, because a cover letter that invents
a project is worse than no cover letter.

1. **Scorers must quote.** A rating of `strong` requires verbatim resume text. No
   quote means the rating is `none`.
2. **The writer never sees the raw resume.** It sees only the attributed quotes the
   scorers extracted — the evidence bundle in `agents/evidence.py`.
3. **The critic polices honesty** against that same bundle, and unsupported claims
   are its most serious finding.
4. **Tailored bullets are verified arithmetically.** A rewritten bullet introducing a
   figure absent from the original is dropped — deterministically, not by another
   model call. This is the failure that gets a candidate caught in an interview.
5. **The fit score is computed, not generated.** Must-haves are weighted 3× and each
   rating is discounted by the worker's confidence. A fit number that changes between
   identical runs is useless.
6. **`skip` is a legitimate answer.** The supervisor routes weak fits to a gap plan
   rather than producing an enthusiastic letter for a role the candidate will not get.

---

## Quick start

```bash
git clone <this repo> && cd job-app-agent
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

cp .env.example .env        # then set GROQ_API_KEY
```

### Streamlit UI

```bash
streamlit run app.py
```

Paste a posting (or a URL) and your resume, review the fit score, give the writer
direction, and get the letter.

### HTTP API

```bash
uvicorn api.main:app --reload --port 8000
```

| Endpoint | Purpose |
|---|---|
| `POST /runs` | Start a run; streams SSE (`progress`, `node`, `interrupt`, `result`) |
| `POST /runs/{thread_id}/resume` | Answer the human-review interrupt; streams the rest |
| `GET /runs/{thread_id}` | Current state, including any pending interrupt |
| `GET /runs/{thread_id}/history` | Superstep-by-superstep audit trail |
| `GET /graph` | The live topology as Mermaid |
| `GET /healthz` | Version, model tiers, checkpoint backend |

```bash
curl -N -X POST localhost:8000/runs \
  -H 'content-type: application/json' \
  -d '{"job_input": "https://boards.greenhouse.io/...", "resume_text": "..."}'
```

The stream ends on an `interrupt` event. Answer it:

```bash
curl -N -X POST localhost:8000/runs/thread-abc123/resume \
  -H 'content-type: application/json' \
  -d '{"approved": true, "tone": "direct", "emphasise": ["the ranking model"]}'
```

### CLI

```bash
job-agent --job posting.txt --resume cv.pdf --auto
job-agent --graph                       # print the topology
```

### Docker

```bash
docker compose up --build               # API on :8000, UI on :8501
```

Both services share the checkpoint volume, so a run suspended in the UI can be
resumed through the API.

---

## Tests

```bash
pytest                                  # 122 tests, no API key required
```

The suite is **fully offline**: `conftest.py` patches `job_agent.llm.get_llm` with a
stub whose `with_structured_output(schema)` returns canned Pydantic objects. The real
prompts, the real `structured()` helper and the real graph topology all execute —
only the network call is replaced.

What it actually pins:

- **Scoring policy** — determinism, must-have weighting, confidence discounting, and
  that an unmet must-have never yields an `apply` verdict.
- **Routing policy** — every guardrail, including that an illegal LLM choice is
  overridden and that a single legal option skips the LLM call entirely.
- **Real concurrency** — the two parsers each block on a `threading.Barrier(2)`. If
  LangGraph serialised them the barrier would time out, so this is positive proof of
  overlapping execution rather than a count of streamed chunks.
- **Interrupt and resume** — including resuming through a *freshly constructed graph
  object* that shares only the persistence layer, which is the real test of
  checkpointing.
- **Graceful degradation** — a worker that raises becomes an explicit `none` with the
  error surfaced, and the other five assessments still produce a report.
- **Loop termination** — a critic that never approves still ships a draft at the cap.
- **The SSE contract** — streams are parsed back into events and asserted on.

---

## Layout

```
src/job_agent/
  config.py          Typed settings; nothing else reads os.environ
  llm.py             Tiered model registry, rate limiter, fallbacks
  schemas.py         Pydantic contracts for every LLM boundary
  state.py           Graph state and its fan-in reducers
  prompts.py         All prompt text, versioned
  serde.py           Hardened checkpoint serialization
  memory.py          Cross-thread long-term store
  observability.py   Structured logging, node spans
  progress.py        Custom stream channel
  runtime.py         Checkpointer/store/cache wiring
  cli.py             Command-line entry point
  agents/            One module per node
  graphs/            Graph assembly
  tools/             Job fetching, resume extraction
api/                 FastAPI + SSE
app.py               Streamlit UI
tests/               122 offline tests
```

---

## Known limitations

- **The critic is not a guarantee.** It catches most unsupported claims but not all;
  in a live run it scored a draft 7.2/10 and refused to approve it, correctly, after
  the letter inferred a detail that was not in the evidence. Read the letter before
  sending it.
- **LinkedIn, Indeed and Glassdoor are not fetchable.** They block server-side
  requests, so the tool fails fast with advice to paste the text rather than
  pretending to work.
- **The long-term store is in-memory.** `memory.py` is backend-agnostic; swap in
  `AsyncPostgresStore` for a multi-replica deployment. The checkpointer is already
  durable.
- **Single-process rate limiting.** `InMemoryRateLimiter` bounds one process. Behind
  several replicas you need a shared limiter.
- **Scanned-PDF resumes are rejected,** not OCR'd.
- **Requirement extraction varies between runs.** The same posting may yield 7 or
  8 requirements, which moves the fit score by a few points. The *aggregation* is
  deterministic given a fixed set of assessments; the parsing upstream of it is
  not. Treat the score as a band, not a measurement.
