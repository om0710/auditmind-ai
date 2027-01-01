# 6. API Specification (contract level)

There is no sign-in (removed 2027-01-01); the Access column refers to the local user's role.

FastAPI generates the full OpenAPI schema at `/docs` once built.

## Conventions

- Base `/api`; `Authorization: Bearer <access token>`.
- Tenant comes from the token. No endpoint accepts `tenant_id`.
- Lists: `?cursor=&limit=` returning `{items, next_cursor}`.
- Errors: `application/problem+json` with `type, title, status, detail, request_id`.
- Another tenant's object returns **404**.
- `Idempotency-Key` header on case creation, start, decisions, report generation.
- Long work returns `202` with a status URL.

## Endpoints

`R` = permission needed. Roles: SA super admin, OA org admin, AM audit manager, IA internal auditor, CO compliance officer, RO read-only reviewer.

| Method and path | Body or query | Returns | Roles |
|---|---|---|---|
| GET `/me` | | the local user, roles, permissions | no sign-in |
| GET, POST, PATCH `/users` | | users and roles | OA |
| POST, PATCH `/platform/organizations` | | create or suspend | SA |
| GET `/dashboard/overview`, `/risk-summary`, `/activity` | date range | aggregates | any tenant user |
| GET, POST `/vendors` | filters | vendors | read: all; write: OA, AM |
| GET `/vendors/{id}`, `/{id}/investigations`, `/{id}/graph` | hops up to 3 | profile, cases, graph | all tenant |
| GET, POST `/purchase-orders`, `/invoices`, `/payments` | filters | records | read: all; write: OA, AM |
| GET, POST `/transactions`, GET `/transactions/{id}` | filters | records | read: all; write: OA, AM |
| POST `/imports` | CSV or XLSX, record type | 202, per-row errors | OA, AM |
| POST `/documents/upload` | multipart, type | 202 `{document_id}` | OA, AM, IA, CO |
| GET `/documents`, `/{id}`, `/{id}/status`, `/{id}/file`, `/{id}/chunks` | | metadata, extraction, file | by permission |
| POST `/search` | query, filters | cited passages | AM, IA, CO |
| GET `/alerts`, PATCH `/alerts/{id}` | dismiss with reason | alerts | AM, IA |
| POST `/investigations` | record IDs, objective | case | AM, IA |
| GET `/investigations`, `/{id}` | status, severity, assignee | cases | all tenant, scoped |
| PATCH `/investigations/{id}` | assignee | case | AM |
| POST `/investigations/{id}/start`, `/resume` | | 202 | AM, IA |
| GET `/investigations/{id}/timeline`, `/findings`, `/evidence` | | case detail | scoped |
| GET `/investigations/{id}/events` | `Last-Event-ID` | SSE stream | scoped |
| GET `/approvals` | status | requests | AM, IA |
| POST `/approvals/{id}/approve`, `/reject`, `/request-evidence`, `/escalate` | comment, case version | decision | AM; IA for low and medium |
| GET `/reports`, POST `/reports/generate`, GET `/reports/{id}/download` | | report, PDF | generate: AM, IA |
| GET `/agents`, `/agents/runs`, `/agents/runs/{id}` | filters | definitions, runs, tool calls | AM, IA, CO |
| GET, PUT `/settings/rules` | | detection rules | CO, OA |
| GET `/audit-logs` | filters | entries | OA, AM |
| GET `/evaluations` | | stored evaluation runs | AM, OA |

## SSE events

`case.status`, `agent.started`, `agent.tool_called`, `agent.completed`, `agent.failed`, `agent.retried`, `finding.created`, `finding.verdict`, `approval.requested`, `report.ready`. Each has a sequence number, stored in `case_events`, so a reconnect loses nothing.

## Decision safety

Decisions include the case `version` the reviewer saw. If the case changed, the API answers `409` and the reviewer reloads.
