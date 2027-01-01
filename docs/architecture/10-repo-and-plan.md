# 10. Repository Structure and Implementation Plan

## Structure

```text
Audit mind AI/
  frontend/{app,components,features,hooks,services,types}
  backend/
    app/{api,core,database,models,schemas,services,workers,utils}
    app/{agents,orchestration,llm,rag,knowledge_graph,integrations,evaluation}
    tests/{unit,integration,security,e2e}
    alembic/
  mcp_servers/local_enterprise_mcp/
  data/{generator,demo,documents,evaluation}
  infrastructure/{docker,scripts,monitoring}
  docs/{architecture,agents,api,security}
  .github/workflows/
  docker-compose.yml  .env.example  Makefile  README.md
```

Changes from your suggestion: `llm/` (one provider boundary), `data/generator/`, and `agents/<name>/` each holding `schema.py`, `tools.py`, `prompt.md`, `agent.py`.

## Phases

Each ends with a summary, file list, actual test output, open issues, and a request for approval.

| Phase | Deliverable | Exit check |
|---|---|---|
| 0 Architecture | These documents | Your approval |
| 1 Foundation | Repo, Compose, FastAPI, Next.js shell, auth, RBAC, row-level security, audit log, migrations, health, CI | Login works; cross-tenant tests pass |
| 2 Data | Core records, imports, uploads, generator with labels | Seed reproducible; constraints tested |
| 3 Documents | Parsing, OCR, chunking, embeddings, hybrid retrieval, citations | Retrieval recall measured |
| 4a Graph base | Neo4j projection and relationship queries | Graph rebuild equals incremental sync |
| 4b Agents | LLM adapter; agents 1 to 9 one at a time; mock MCP server | Each agent has unit and data tests |
| 5 Orchestration | LangGraph, checkpoints, interrupts, events | **ABC Technologies scenario end to end**; kill and resume test |
| 6 Graph intelligence | Deeper vendor investigation and scenarios | Graph scenarios pass |
| 7 Frontend | All pages on real APIs, design and accessibility review | Playwright tests; no dead controls |
| 8 Evaluation and security | Benchmark, baselines, injection and permission tests | Measured report |
| 9 Production | Images, observability, load test, docs, demo, production-readiness review | Clean install from README |

Two changes from your order: graph ingestion moves before the Vendor agent, which depends on it; tenant isolation and permissions are built and tested in Phase 1, not left to Phase 8. Phase 8 re-audits them.

## First demonstration: ABC Technologies

Invoice ₹8,00,000, PO ₹6,00,000, payment ₹8,00,000, no approval found.

Expected: a ₹2,00,000 difference; ₹2,00,000 potential exposure (paid above supported amount); approval reported as "not found in available systems"; contract searched for permitted charges; verdict from evidence; report; human decision recorded. 18% GST on ₹6,00,000 would give ₹7,08,000, so the system must check the tax basis and not assume tax explains the gap. A second variant contains an approved extra-charge clause, where the correct result is that the concern is explained.

## Risks

| Risk | Response |
|---|---|
| This machine has 8 GB RAM and about 3.6 GB free disk | Must be resolved before Phase 1 |
| Scope is very large | Vertical slice first; each phase stands on its own for your portfolio |
| LLM variance and cost | Deterministic core, budgets, replay tests |
| Scanned-document accuracy | Confidence thresholds and human review |
| Library versions move quickly | Pin at Phase 1 with a lock file |

Versions seen on the public registries on 2026-12-30: LangGraph 1.3.6, FastAPI 0.170.6, Pydantic 2.14.4, SQLAlchemy 2.1.10, `anthropic` 2.25.0, Next.js 16.5.3, React 19.3.1, Tailwind 4.3.5.
