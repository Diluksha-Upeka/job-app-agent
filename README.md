# Job Application Agent

**A multi-agent LangGraph system that tells you whether to apply, proves it with quotes from your resume, and only then writes the letter.**

`LangGraph 1.2` · `Groq` · `FastAPI + SSE` · `Streamlit` · `SQLite checkpoints` · `129 offline tests`

![Results](docs/img/evidence.png)

---

## System

```mermaid
flowchart LR
    subgraph Clients
        UI["Streamlit UI"]
        API["FastAPI · SSE"]
        CLI["CLI"]
    end

    subgraph Runtime["LangGraph runtime"]
        G(["Compiled StateGraph<br/>13 nodes"])
        RL["Shared rate limiter"]
    end

    subgraph Persistence
        CP[("SQLite checkpointer<br/>thread state · interrupts")]
        ST[("Long-term store<br/>parsed profiles")]
        CA[("Node cache<br/>JD parse · 1h TTL")]
    end

    subgraph Groq
        H["HEAVY · gpt-oss-120b<br/>parse · write · critique"]
        F["FAST · gpt-oss-20b<br/>score · route"]
        FB["FALLBACK · qwen3"]
    end

    UI & API & CLI --> G
    G <--> CP & ST & CA
    G --> RL --> H & F
    H -. on failure .-> FB
    F -. on failure .-> FB
```

The graph is the product. Every client is a thin shell over the same compiled graph, and every run is a checkpointed thread, so you can start a run in the UI and resume it through the API.

---

## The agent graph

```mermaid
flowchart TD
    S((start)) --> intake

    subgraph Ingest
        intake["intake<br/><i>no LLM · validate · fetch</i>"]
        jd["jd_parser"]
        rp["resume_parser"]
    end

    subgraph Score["Score · map-reduce"]
        gate["scoring_gate"]
        w1["scorer"]
        w2["scorer"]
        wn["scorer ×N"]
        fit["fit_scorer<br/><i>no LLM · defer=True</i>"]
    end

    subgraph Decide
        sup{{"supervisor<br/>Command(goto)"}}
        adv["advisor<br/><i>gap plan</i>"]
        tail[["resume_tailor<br/><i>subgraph</i>"]]
        hr[/"human_review<br/>interrupt()"/]
    end

    subgraph Generate["Generate · reflection loop"]
        wr["cover_letter_writer"]
        cr["critic"]
    end

    fin["finalize"] --> E((done))

    intake -->|ok| jd & rp
    intake -.->|rejected| fin
    jd & rp --> gate
    gate -->|"Send() per requirement"| w1 & w2 & wn
    w1 & w2 & wn --> fit --> sup
    sup -.->|unscored left| gate
    sup -.-> adv & tail & hr & fin
    adv & tail --> sup
    hr -.->|approved| wr
    hr -.->|declined| fin
    wr --> cr
    cr -.->|"below bar, cycles left"| wr
    cr -.->|approved or cap| fin

    classDef nollm fill:#0f2a1f,stroke:#34D399,color:#d1fae5
    classDef llm fill:#1e1b3a,stroke:#8B5CF6,color:#ede9fe
    classDef human fill:#2a1f0f,stroke:#FBBF24,color:#fef3c7
    class intake,fit,gate,fin nollm
    class jd,rp,w1,w2,wn,sup,adv,tail,wr,cr llm
    class hr human
```

<sub>🟢 deterministic &nbsp; 🟣 LLM &nbsp; 🟡 human. Dotted edges are conditional or `Command`-driven. `GET /graph` serves the live topology, so it can't drift from the code.</sub>

---

## Design decisions

| Decision | Why |
|---|---|
| **One scorer per requirement** (`Send()` fan-out) | One call grading 12 requirements anchors on a vibe and backfills. Twelve focused calls are better calibrated, run in parallel, and fail in isolation. |
| **Fit score computed, not generated** | A number that changes between identical runs is useless. Must-haves weigh 3×, each discounted by scorer confidence. |
| **Supervisor is bounded, not trusted** | `_guardrails()` computes the legal next steps; the model picks from those. An illegal choice is overridden and logged. The routing policy is a pure function you can unit-test without an API key. |
| **Interrupt *after* scoring** | Ask the human when their input is worth something: once they can see the score and the gaps. |
| **Separate critic** | A writer reviewing itself defends what it just wrote. The critic sees only the evidence, so its main job is catching unsupported claims. |
| **Keyed fan-in reducer** | `operator.add` duplicates entries when a superstep replays after resume. `merge_assessments` merges on `requirement_id`. |
| **`skip` is a valid answer** | Weak fits get a two-week gap plan, not an enthusiastic letter for a job you won't get. |

---

## Scoring: dynamic map-reduce

```mermaid
flowchart LR
    spec["JobSpec<br/>N requirements"] --> d{"dispatch_scorers"}
    d -->|"must-haves first<br/>≤ max_concurrent"| W["wave 1: Send() × k"]
    W --> R[("merge_assessments<br/>keyed reducer")]
    R --> sup{"supervisor"}
    sup -->|unscored remain| d
    sup -->|all scored| fit["fit_scorer<br/>weighted · deterministic"]
    W -. "worker raises" .-> deg["degrade to strength=none<br/>confidence=0 · error surfaced"]
    deg --> R
```

The fan-out width comes from the parsed posting at runtime. A capped wave never silently drops requirements: the supervisor loops until every one is scored, bounded by a wave counter.

---

## Grounding: how it avoids lying for you

```mermaid
flowchart LR
    CV["Resume"] --> SC["Scorers<br/>must quote verbatim"]
    SC --> EB["Evidence bundle<br/>quotes only"]
    EB --> WR["Writer<br/><b>never sees raw resume</b>"]
    EB --> CR["Critic<br/>flags unsupported claims"]
    WR <--> CR
    CV --> TL["Tailor"] --> VF["Verifier<br/>drops bullets with new numbers"]

    style EB fill:#1e1b3a,stroke:#8B5CF6,color:#ede9fe
    style VF fill:#0f2a1f,stroke:#34D399,color:#d1fae5
```

The verifier is plain arithmetic, not another model call. A rewritten bullet that introduces a figure missing from the original ("47 clusters") is dropped. That's the failure that gets a candidate caught in an interview.

---

## Durable human-in-the-loop

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant A as API / UI
    participant G as Graph
    participant C as Checkpointer

    U->>A: POST /runs (posting + resume)
    A->>G: stream(state, thread_id)
    G-->>A: progress events (SSE)
    G->>C: checkpoint every superstep
    G-->>A: interrupt { fit_report, gaps, question }
    Note over G,C: Run suspended. The process can exit.
    U->>A: POST /runs/{id}/resume { approved, tone, emphasise }
    A->>G: Command(resume=direction)
    C-->>G: restore state
    G-->>A: draft → critique → revise → result
```

---

## Production hardening

| Concern | Implementation |
|---|---|
| Structured output everywhere | Pydantic contracts at every LLM boundary, nothing parses prose |
| Provider quirks | Groq rejects `null` for arrays server-side → `NullableList` coerces it |
| Smart retries | `RetryPolicy(retry_on=_should_retry)`: retries 429, 5xx and `tool_use_failed` 400s, fails fast on auth or bad requests |
| Cost control | Model tiers, one process-wide rate limiter, `CachePolicy` on the JD parse, bounded loops everywhere |
| Fallbacks | `with_fallbacks` on every client |
| Checkpoint safety | msgpack allowlist instead of permissive deserialization |
| Observability | JSON logs with run/node correlation, custom stream channel, per-superstep audit trail |
| Long-term memory | Parsed profiles cached across threads by resume fingerprint |

---

## The UI

| Input | Agents working | Human review | Letter + critic |
|---|---|---|---|
| ![](docs/img/input.png) | ![](docs/img/progress.png) | ![](docs/img/review.png) | ![](docs/img/letter.png) |

Glass panels, system typography, and motion that respects reduced-motion settings. The progress orb is driven live by the graph's `custom` stream. Evidence rows expand to show the verbatim resume quote. All model output is HTML-escaped before rendering.

---

## Run it

```bash
pip install -e ".[dev]" && cp .env.example .env     # set GROQ_API_KEY

streamlit run app.py                                # UI      → :8501
uvicorn api.main:app --port 8000                    # API     → :8000
job-agent --job posting.txt --resume cv.pdf --auto  # CLI
docker compose up --build                           # both, sharing one checkpoint volume
pytest                                              # 129 tests, no API key needed
```

<details>
<summary><b>API</b></summary>

| Endpoint | |
|---|---|
| `POST /runs` | Start a run, stream SSE: `progress` `node` `interrupt` `result` |
| `POST /runs/{id}/resume` | Answer the interrupt, stream the rest |
| `GET /runs/{id}` | Current state + pending interrupt |
| `GET /runs/{id}/history` | Superstep audit trail |
| `GET /graph` | Live topology (Mermaid) |
| `GET /healthz` | Version, models, backend |

</details>

<details>
<summary><b>What the tests pin</b></summary>

Fully offline: `get_llm` is patched with a fake whose structured output returns canned Pydantic objects. The real prompts, graph and reducers all run.

- Scoring policy: determinism, weighting, an unmet must-have never yields `apply`
- Routing guardrails: illegal choices overridden, single legal step skips the LLM
- Real concurrency: parsers rendezvous on a `threading.Barrier(2)`, which proves they overlap
- Interrupt/resume through a *freshly built* graph sharing only the checkpointer
- Graceful degradation, loop termination at the revision cap, the SSE contract
- UI: full analyse → review → write flow via Streamlit `AppTest`, and HTML escaping

</details>

<details>
<summary><b>Layout</b></summary>

```
src/job_agent/
  agents/     one module per node
  graphs/     graph assembly, retry + cache policy
  tools/      job fetching, resume extraction
  config · llm · schemas · state · prompts · serde · memory · observability · runtime
api/          FastAPI + SSE
ui/           design system + HTML components
app.py        Streamlit shell
```

</details>

---

## Known limits

- **The critic lowers the risk of unsupported claims; it doesn't remove it.** Read the letter before you send it.
- **LinkedIn, Indeed and Glassdoor block fetching.** The tool fails fast and asks you to paste the text.
- **Single-process rate limiting and an in-memory store.** For multiple replicas, swap in `AsyncPostgresStore` and a shared limiter.
- **The fit score is a band, not a measurement.** Aggregation is deterministic, but requirement extraction upstream varies by ±1 item.
