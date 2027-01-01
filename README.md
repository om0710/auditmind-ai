# AuditMind AI

Evidence-grounded, multi-agent audit investigation platform for enterprise procurement.

The system reports potential concerns for human review. It never determines that fraud occurred.

**Live demo (view only, made-up data): https://auditmind-demo.vercel.app**

![How one problem travels through the system](docs/figures/workflow.png)

**There is no sign-in.** Every request acts as one local user (`LOCAL_USER_EMAIL`, by default the demo audit manager). Run it only on your own machine and never expose it to a network.

## Status

**Phases 1 to 9 are built, but this is not ready for real company data. The language-model parts of the agents have never run against the real API.** See the [production readiness review](docs/production-readiness.md), [operations](docs/operations.md) and [demo guide](docs/demo-guide.md).

| Works and is tested | Built, tested only with a scripted stand-in | Not built or not verified |
|---|---|---|
| Roles, tenant isolation, audit log | Claude API adapter (structured output, refusal handling) | Mock MCP server |
| Records, imports, uploads, OCR, search, citations | Reading invoice documents | PDF reports, case assignment |
| 13 detection rules that open cases | Judging contract and policy clauses | CI (never run) |
| LangGraph runs with checkpoints and resume after a killed worker | Verification verdicts, written report summary | Sweep for many workers under load |
| Human approve, reject, escalate, request evidence | Follow-up questions raised by the verifier | |

## Knowledge graph

Neo4j holds a copy of the records: vendors, bank accounts, tax IDs, addresses, orders, invoices, payments, approvers, departments and cases. PostgreSQL stays the source of truth; a tenant's graph is rebuilt when its records change. The Vendor agent uses it for shared details, payments into another vendor's account and common approvers. The Graph page shows up to 3 steps from a vendor. Without Neo4j everything else works, and the case says graph analysis was unavailable.

For local use without Docker, unpack [Neo4j Community 5.26](https://neo4j.com/deployment-center/) (needs Java 17 or 21) into `.local/neo4j/server`, set `NEO4J_URI=bolt://127.0.0.1:7687` and `NEO4J_PASSWORD` in `.env`, then:

```bash
make graph-db
```

The graph tests are skipped when Neo4j is not running, which includes CI as configured today.

## Screens

Overview (risk figures), Cases (filters; findings, evidence viewer, figures, timeline, agent activity, review), Approvals queue, Vendors (profile, related cases, editing), Records and imports, Documents, Search, Users, Audit log. Charts are plain bars with every value written out. Checked by hand at desktop and phone width, light and dark: no sideways overflow, unlabelled field or text below 4.5:1 contrast on the pages sampled. There are no automated browser tests and no screen-reader test yet.

## Agents

Open **Cases**, press **Check records**, then **Investigate** on a case. The investigation worker (`make investigator`) must be running. The run pauses for your decision: approve, reject, or ask for more evidence. High and critical cases need an audit manager.

With the model off (the default), every finding stays "inconclusive": nothing has checked for evidence that would explain it. To turn it on, sign in with `ant auth login` (or set `ANTHROPIC_API_KEY`), add `LLM_ENABLED=true` to `.env` and restart the API. Case records and document text are then sent to Anthropic, and usage is billed.

## Measured results

On synthetic data only. Real documents will do worse. Full results, baselines and security findings: [evaluation report](docs/evaluation-report.md).

The rules find every labelled signal in the scenarios they were built for, but only **2 of 11** new situations written afterwards. Run `make eval` to reproduce.

**Retrieval** (30 questions written by the author of the system, 466 passages):

| Search | Recall@1 | Recall@5 | MRR |
|---|---|---|---|
| Meaning only (vectors) | 0.80 | 0.90 | 0.84 |
| Words only | 0.27 | 0.50 | 0.35 |
| Both, fused | 0.50 | 0.80 | 0.60 |
| Both, fused, reranked (used) | 0.83 | 0.90 | 0.87 |

With the document kind and vendor given, the last row is 0.87 / 0.97 / 0.90. Reranked hybrid search is only slightly better than vectors alone here.

**OCR** (200 invoices rendered as images, exact match):

| Field | Clean image | Degraded image |
|---|---|---|
| Invoice number | 71% | 55% |
| Total | 99% | 89% |
| GST amount | 100% | 91% |
| Vendor name | 100% | 92% |

Invoice numbers are weak because the digit 0 is often read as the letter O. Do not match records on OCR text alone.

**Detection rules** (20 labelled scenarios, no model): every labelled signal was found. 2 of 23 alerts were not in the labels (both true of the data). Exposure matched in 18 of 20; the other two are charges a contract permits, which only the model review can recognise. The rules and the data have the same author, so this shows they do what was intended, not how they would do on real records.

Reproduce with `python -m app.evaluation.retrieval`, `.ocr` and `.detection` from `backend/`. Reports are in `data/evaluation/reports/`.

## Demo company

After `make db migrate`:

```bash
make seed
make process
```

This creates "Bharat Precision Components (Demo)": 50 vendors, 100 employees, 150 purchase orders, 200 invoices, 200 payments, 30 contracts and 15 policies, with PDF, DOCX, XLSX, CSV and scanned-image files. The app opens as this company's audit manager. The answer key for the 20 scenarios is written to `data/evaluation/` and is never loaded into the database. Everything is fictional. The same seed gives the same records and labels.

## Run locally without Docker

Needs PostgreSQL 17 or newer with [pgvector](https://github.com/pgvector/pgvector) (command-line tools on PATH), Tesseract (on macOS: `brew install tesseract pgvector`), Python 3.12+, [uv](https://docs.astral.sh/uv/) and Node 22.

Install dependencies:

```bash
cd backend && uv sync && cd ../frontend && npm ci && cd ..
```

Start a private database (port 54329, creates `.env` with random secrets) and apply migrations:

```bash
make db migrate
```

Run the API, then the web app in a second terminal:

```bash
make api
```

```bash
make web
```

In another terminal, start the document worker (the first run downloads about 150 MB of local models):

```bash
make worker
```

In one more, start the investigation worker:

```bash
make investigator
```

Open http://localhost:3000 (run `make seed` first). API documentation: http://localhost:8000/api/docs. Stop the database with `make db-stop`.

## Run with Docker

Copy `.env.example` to `.env`, and fill in the four secrets.

```bash
docker compose up --build
```

The images need several GB of free disk and have been tested on one Mac only. See [operations](docs/operations.md).

## Frontend types

After changing an API schema, run `make types`.

## Tests

```bash
make test lint
```

Tests create a temporary PostgreSQL server and remove it afterwards. To use an existing server, set `TEST_PG_ADMIN_URL` to a superuser URL ending in `/postgres`. **The tests drop and recreate the roles `auditmind_owner` and `auditmind_app`, so never point them at a server that holds real data.**

## Deployment notes

- Back up `DATA_ENCRYPTION_KEY`. Without it, stored bank and tax numbers cannot be read or matched.
- Uploaded files are not scanned for malware.
- Migration 0003 creates the `vector` extension, which needs a database superuser once.
- The warning for instruction-like text is a simple pattern match. It helps reviewers; it is not protection.
- OCR is English only.
- Do not deploy this anywhere others can reach it: there is no sign-in.
- The API must connect as a role without `SUPERUSER` or `BYPASSRLS`; readiness fails otherwise.

## Architecture documents

| # | Document |
|---|---|
| 1 | [Product architecture](docs/architecture/01-product.md) |
| 2 | [System architecture](docs/architecture/02-system.md) |
| 3 | [Agents and responsibility matrix](docs/agents/03-agents.md) |
| 4 | [LangGraph workflow](docs/agents/04-orchestration.md) |
| 5 | [Database ER diagrams](docs/architecture/05-database.md) |
| 6 | [API specification](docs/api/06-api.md) |
| 7 | [Frontend information architecture](docs/architecture/07-frontend.md) |
| 8 | [Security architecture](docs/security/08-security.md) |
| 9 | [Evaluation framework](docs/architecture/09-evaluation.md) |
| 10 | [Repository structure and phase plan](docs/architecture/10-repo-and-plan.md) |
