# 2. System Architecture

```mermaid
flowchart TB
  UI[Next.js web app] -->|REST and SSE| API[FastAPI]
  API --> PG[(PostgreSQL and pgvector)]
  API --> R[(Redis)]
  R --> W[Worker: ingestion, monitoring, LangGraph]
  W --> PG
  W --> N[(Neo4j)]
  API --> N
  W --> AD[LLM adapter]
  AD --> CL[Claude API]
  W --> EMB[Local embeddings and reranker]
  W --> MCPC[MCP client]
  MCPC --> MCPS[Mock enterprise MCP server]
  MCPS --> SVC[Read services]
  SVC --> PG
  API --> FS[File storage adapter]
  W --> FS
  W -.traces.-> OBS[Langfuse and OpenTelemetry]
  API -.traces.-> OBS
```

## Processes

| Process | Responsibility |
|---|---|
| `web` | UI only; holds no business rules |
| `api` | Auth, validation, reads, writes, enqueue, SSE |
| `worker` | Long jobs: document pipeline, monitoring, investigations, graph sync |
| `mcp` | Mock "external enterprise system" exposing tools |

This is a **modular monolith**: one backend codebase run as `api` and `worker`. Microservices would add network failure modes and deployment cost with no benefit at this size. Module boundaries (`services/`, `agents/`, `rag/`) keep a later split possible.

## Technical decisions

| Decision | Choice | Why | Trade-off or alternative |
|---|---|---|---|
| Source of truth | PostgreSQL | Transactions, constraints, row-level security | None serious |
| Vectors | pgvector in the same database | One isolation model; joins with metadata | A dedicated vector DB only if scale demands it |
| Search | Vector plus Postgres full-text, fused by reciprocal rank fusion, then reranked | Invoice numbers and clause IDs need exact matching | The reranker costs memory and can be switched off |
| Graph | Neo4j as a **rebuildable projection** of Postgres, fed by an outbox table | No dual writes; drift can always be repaired | Graph lags by seconds |
| Queue | Redis with `arq` | Small and async-native | Check its maintenance status before Phase 1; fallback is Celery |
| Orchestration | LangGraph with the Postgres checkpointer | Durable state, parallel fan-out, interrupts | Framework lock-in, limited by keeping agent logic in plain Python |
| LLM access | Own thin adapter over the official `anthropic` SDK | Exact control of structured output, refusals, usage and cost | We write what `langchain-anthropic` would give us |
| Embeddings | Local `fastembed`, `BAAI/bge-small-en-v1.5` (384 dimensions) | Free and offline | English only; lower recall than large hosted models |
| Parsing | `pdfplumber`, `python-docx`, `openpyxl`, Tesseract for scans | Permissive licences; page positions for citations | Weak on complex scanned tables; low-confidence fields go to human review |
| PDF reports | ReportLab | Pure Python, no system libraries | Layout is written in code |
| Live updates | SSE over `fetch` streaming, events persisted | Resume with `Last-Event-ID`; native `EventSource` cannot send auth headers | Slightly more client code |
| Files | Storage adapter, local disk first | No cloud needed for development | S3-compatible adapter later |
| Tracing | OpenTelemetry, plus Langfuse **Cloud** (optional, synthetic data only) | Self-hosting Langfuse needs several extra services, too heavy for this machine | Data leaves the machine when enabled |

## LLM configuration

One adapter; the model is configurable per agent. Prices are per million tokens, from the reference bundled with my tooling, dated 2026-12-10.

| Model | Input | Output |
|---|---|---|
| `claude-opus-5-6` (default) | $4.00 | $20.00 |
| `claude-sonnet-5-6` | $2.00 | $10.00 |
| `claude-haiku-5-5` (prompts up to 100K) | $0.10 | $0.50 |

**Cost per investigation is an estimate, not a measurement.** Assuming about 80K input and 12K output tokens per case: Opus about $0.56, Sonnet about $0.28, Haiku about $0.014. A run of 20 evaluation scenarios on Opus would be about $11. Real numbers will come from the `llm_calls` table.

Rules the adapter enforces:

- Structured output through `output_config.format` with a JSON schema, then Pydantic validation.
- No forced `tool_choice` (current Opus and Sonnet reject it).
- `effort` set explicitly per agent.
- `stop_reason` checked before content is read; `refusal`, `schema_enforcement_failed` and `max_tokens` are handled as failures. Server-side refusal fallback is enabled.
- Prompt caching: frozen system prompt and tool list first, case data last.
- Every call records model, tokens, latency and cost.

The API's built-in citations cannot be combined with structured output, so **our own code verifies citations** (see the agent document). That check also works with any other provider.

A provider interface allows another vendor or a local model later. Without an API key, tests run against recorded responses. These are labelled replays and are never reported as evaluation results.

## Continuous and manual modes

```mermaid
flowchart LR
  T[New record or processed document] --> O[Outbox] --> Q[Queue] --> M[Monitoring rules]
  M -->|no alert| X[Done, no LLM used]
  M -->|alert| K{Open case with same fingerprint?}
  K -->|yes| U[Attach alert]
  K -->|no| C[Create case]
  C --> P{Severity reaches auto-start setting?}
  P -->|yes| S[Start graph]
  P -->|no| I[Wait in Investigation Center]
  H[Manual request] --> C2[Create case]
  C2 --> S
```

The auto-start threshold and a daily spend cap stop a bulk import from starting hundreds of paid investigations.

## Ingestion pipeline

`upload -> validate (content type, size, hash) -> quarantine -> extract text or OCR -> classify -> extract fields -> chunk with page and position -> embed -> index`

Status: `uploaded, validating, extracting, classifying, indexing, ready, needs_review, failed`. A duplicate hash within a tenant is linked, not reprocessed.

## Reliability and observability

- Jobs are keyed and idempotent; failed jobs are kept with their error.
- `/health/live` and `/health/ready` (Postgres, Redis, Neo4j).
- JSON logs with `request_id`, `tenant_id`, `case_id`, `run_id`; secrets and bank numbers redacted.
- If Neo4j is down, graph analysis is marked unavailable in the case. It is never silently skipped.
