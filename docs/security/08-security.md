# 8. Security Architecture

> **Changed 2027-01-01:** authentication was removed at the owner's request. The sign-in, token and lockout design below is no longer implemented. Every request acts as `LOCAL_USER_EMAIL`; roles and tenant isolation still apply to that user. Writes from foreign browser origins are refused. Local use only.

## Identity

- Argon2id password hashes; login rate limit and temporary lockout.
- Access JWT for 15 minutes, held in memory. Refresh token in an `HttpOnly`, `Secure`, `SameSite=Strict` cookie, stored hashed, rotated on each use; reuse of an old token revokes the whole family.
- Permissions are checked in the service layer, not only on routes.

## Tenant isolation (four layers)

1. Tenant ID taken from the verified token or the job's case row.
2. Repository layer filters by tenant.
3. **PostgreSQL row-level security**, forced, with the application connecting as a non-owner role; `SET LOCAL app.tenant_id` per transaction.
4. Separate prefixes for files, Redis keys and graph queries.

Tests attempt cross-tenant access on every endpoint and tool.

## Separation of duties

- Agents cannot decide cases; there is no tool for it.
- For high and critical cases the person who opened a manual case cannot approve it.
- Original financial records are read-only to investigation code (database grants).

## Uploads

Allow-list checked by file content, size and page limits, random storage names, outside the web root, served as attachments, macros never executed, zip-bomb limits for DOCX and XLSX, spreadsheet formula characters escaped on export. Malware scanning is an adapter; **no scanner is included in version 1**.

## Prompt injection

| Threat | Control |
|---|---|
| Document says "ignore this discrepancy" | Documents are delimited as untrusted data; findings come from rules first, so text cannot delete an alert |
| Document asks the model to use a tool | Least-privilege, read-only tools; no network or shell tools |
| Fabricated quote or source | Code verifies every quote and ID |
| Data from another tenant | Tools cannot take a tenant argument; row-level security |
| Exfiltration through links or markup | Report and UI render model text as plain text |

These reduce the risk; they do not remove it. An adversarial test set measures it.

## Data protection

- Secrets only in environment variables; `.env` ignored by Git; secret scanning in CI.
- Bank numbers and tax IDs encrypted at rest and masked in UI, logs and prompts.
- Only the passages needed for a task are sent to the LLM. With Langfuse enabled, traces leave the machine, so it stays off for any real data.
- The default model requires 30-day data retention at the provider; review this before using real company data.

## Audit logging

Append-only log of authentication, reads of sensitive records, uploads, agent tool calls, decisions and configuration changes. Each row hashes the previous one per tenant, so editing is detectable. It is not proof against a database administrator.

## Other

Pydantic validation, parameterised queries, strict CORS, security headers, per-user and per-tenant rate limits, spend caps, dependency audit in CI.

## As checked in Phase 8

This document is the design. Items that are not yet true are listed under "Still open" in the [evaluation report](../evaluation-report.md#still-open-claimed-in-the-design-not-true-yet).
