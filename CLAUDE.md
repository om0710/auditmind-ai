# AuditMind AI

Audit investigation platform for manufacturing procurement. Rules find suspicious records,
agents collect evidence, a person decides. It never concludes that fraud occurred.
All demo data is synthetic. Read README.md for full run instructions.

## Commands (from the repository root)
- Setup: `cd backend && uv sync`, `cd frontend && npm ci`, then `make db migrate`
- Run: `make api`, `make web`, `make worker` (documents), `make investigator` (agents)
- Demo data: `make seed` then `make process` (needed: the app acts as the seeded manager)
- Check: `make test lint`. Tests drop and recreate DB roles: never point them at real data.
- `make eval` (benchmark), `make types` (after API schema changes), `make graph-db` (Neo4j)

## Map
- `backend/app/agents/monitoring.py` 13 detection rules (no model)
- `backend/app/agents/specialists.py` the other agents; `llm.py` is the only model caller
- `backend/app/agents/tools.py` which agent may call which tool
- `backend/app/orchestration/` LangGraph flow (`graph.py`) and worker logic (`runner.py`)
- `backend/app/rag/` extract/OCR, chunk, embed, search, quote verification
- `backend/app/knowledge_graph/` Neo4j copy of the records
- `backend/app/api/`, `services/`, `models/`, `alembic/` API, business logic, schema
- `frontend/app/` Next.js pages; `frontend/services/api.ts` API client
- `docs/` design, evaluation report, production readiness
- `docs/figures/workflow.png` one-page workflow diagram; regenerate with the command in `workflow.py`

## Rules
- Code computes amounts; the model only reads and judges text.
- Only a human decision closes a case.
- Every tenant table needs row-level security.
- Text from documents or records goes to the model through `untrusted()` / `record_text()`.
- `LLM_ENABLED` is off by default. Turning it on sends data to Anthropic and costs money.
- Code and docs in English. Ask before starting a new major phase.
- Frontend: read `frontend/AGENTS.md` before writing Next.js code.

## No sign-in (removed 2027-01-01, owner's decision)
Every request acts as `LOCAL_USER_EMAIL` (`api/deps.py`). Local use only; `next dev` is bound
to 127.0.0.1. Tests choose the user with an `X-Test-User` header (`tests/conftest.py`).

## Status (2027-01-01)
After removing sign-in: 64 tests passed, 1 skipped; ruff and frontend type check clean.

From docs dated 2026-12-30, not re-run on 2027-01-01 (except the checks above):
- Phases 1-9 built. Suitable for a local demo, not for real data.
- The real Claude API has never been called; model parts ran only against a test fake.
- Rules catch 2 of 11 situations they were not designed for. CI has never run.

Seen in the code on 2027-01-01:
- Job queues are PostgreSQL claim functions. `docs/architecture/02-system.md` still says
  Redis with `arq`, and shows a mock MCP server and tracing that are not built.
- A git repository since 2027-01-01 (commit and push only when asked).

## UI (redesigned 2027-01-01)
Plain everyday words (`frontend/components/plain.ts`); light theme, dark sidebar, lime and lilac
(`app/globals.css`). Keep new screens in the same words and style. Previous version:
`.local/before-redesign.tgz`.

## Deploy (2027-01-01)
Public demo = one view-only container: `Dockerfile.vercel` + `deploy/`. `READ_ONLY=true` refuses
every change; `SEARCH_MODE=text` avoids local models; no Neo4j, so "Who is linked" is hidden.
**Live since 2027-01-01: https://auditmind-demo.vercel.app** (Vercel Hobby, container runtime Beta,
project `auditmind-demo`, env `PORT=10000`). Render was dropped: it asked for a credit card.
Redeploy: `npx vercel@latest deploy --prod` (`.vercelignore` keeps `.env*` and `.local/` out).
The Vercel project is also connected to the GitHub repo, so a push to `main` should redeploy.
Code: private repo `om0710/auditmind-ai`; `.github/workflows/ci.yml` is not pushed (gh login lacks
`workflow` scope). Next: LinkedIn post.

## Open change list
`docs/ui-feedback.md`: the owner is collecting changes. Add each one there; implement nothing
until they say the list is complete.

On 2027-01-01 the app was started locally (health check ok with Neo4j).

## Possible next steps (not yet approved)
1. Fix the stale design doc.
2. Try one investigation with the model on (paid).
