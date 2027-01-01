# 5. Database Design

## ER diagram: identity, procurement, documents

```mermaid
erDiagram
  organizations ||--o{ users : has
  users }o--o{ roles : assigned
  roles }o--o{ permissions : grants
  users ||--o{ refresh_tokens : holds
  organizations ||--o{ departments : has
  departments ||--o{ employees : employs
  organizations ||--o{ vendors : registers
  vendors ||--o{ vendor_bank_accounts : uses
  vendors ||--o{ contracts : signs
  vendors ||--o{ purchase_orders : receives
  departments ||--o{ purchase_orders : raises
  purchase_orders ||--|{ po_lines : contains
  purchase_orders ||--o{ goods_receipts : fulfilled_by
  vendors ||--o{ invoices : submits
  purchase_orders |o--o{ invoices : billed_by
  invoices ||--|{ invoice_lines : contains
  invoices |o--o{ payments : settled_by
  payments ||--|| transactions : posted_as
  employees ||--o{ expense_claims : files
  employees ||--o{ transaction_approvals : gives
  documents ||--o{ document_chunks : split_into
  documents |o--o| contracts : source_of
  documents |o--o| policies : source_of
  documents |o--o| invoices : source_of
```

## ER diagram: investigation and governance

```mermaid
erDiagram
  alerts }o--o| investigation_cases : grouped_into
  investigation_cases ||--o{ case_links : covers
  investigation_cases ||--o{ investigation_findings : has
  investigation_findings ||--o{ evidence_records : backed_by
  investigation_findings ||--o{ calculations : quantified_by
  investigation_cases ||--o{ agent_runs : executes
  agent_runs ||--o{ agent_messages : emits
  agent_runs ||--o{ tool_calls : makes
  agent_runs ||--o{ llm_calls : makes
  investigation_cases ||--o{ approval_requests : awaits
  approval_requests ||--o| case_decisions : answered_by
  investigation_cases ||--o{ reports : produces
  investigation_cases ||--o{ case_events : records
  users ||--o{ notifications : receives
  users ||--o{ audit_logs : acts
```

## Additions to your table list, and why

| Table | Needed for |
|---|---|
| `po_lines`, `invoice_lines`, `goods_receipts` | Comparing quantities, prices and delivery |
| `transaction_approvals` | The business approval records that agents search for. Different from `approval_requests`, which is human review of a case |
| `expense_claims` | Employee expense violations are in scope |
| `vendor_bank_accounts` | Shared-account detection; numbers encrypted, with a keyed hash for matching and last 4 digits for display |
| `approval_limits` | Who may approve how much |
| `alerts`, `detection_rules` | Monitoring output and versioned thresholds |
| `calculations` | Formula and source IDs for every figure |
| `case_links`, `case_events`, `case_decisions` | Scope, timeline, decisions |
| `tool_calls`, `llm_calls` | Audit of agent actions, tokens and cost |
| `reports`, `outbox`, `refresh_tokens` | Versioned reports, graph sync, token rotation |

## Conventions

- `id uuid` primary key; `tenant_id` on every tenant table; `created_at`, `updated_at` in UTC.
- Money is `numeric(18,2)` with `currency char(3)`; never floating point.
- Composite foreign keys `(tenant_id, id)`, so a row cannot reference another tenant's row.
- Status columns are `text` with `CHECK` constraints.
- Indexes: `(tenant_id, status)`, `(tenant_id, vendor_id, date)`, normalised invoice number, document hash, HNSW on embeddings, GIN on full-text.
- Invoice numbers are **not** unique, because duplicates must be storable to be detected.
- `evidence_records`, `audit_logs`, `case_decisions`: insert only for the application role.
- Migrations with Alembic; a test checks that every tenant table has a row-level security policy.

## Neo4j model

Nodes: `Vendor, Employee, Invoice, PurchaseOrder, Payment, Contract, BankAccount, Department, Transaction, InvestigationCase`, plus `Address`, `TaxId`, `Phone` for shared-attribute detection. Every node has `tenant_id` and `pg_id`.

| Relationship | Example |
|---|---|
| `SUBMITTED` | Vendor to Invoice |
| `PAID_TO` | Payment to Vendor |
| `REFERENCES` | Invoice to PurchaseOrder, Payment to Invoice |
| `APPROVED_BY` | PurchaseOrder to Employee |
| `ASSOCIATED_WITH` | Vendor to BankAccount, Address, TaxId (with source record) |
| `BELONGS_TO` | Employee to Department |
| `GOVERNED_BY` | PurchaseOrder to Contract |
| `INVESTIGATED_IN` | Any entity to InvestigationCase |
| `RELATED_TO` | Declared relationships only, with source |

Relationships are built from structured records, not guessed by a model. Neo4j Community has no per-database access control, so tenant filtering is enforced in one repository class that every query goes through, with tests.

## Graph as built in Phase 6

- Code: `backend/app/knowledge_graph/repository.py`, the only module that talks to Neo4j.
- No outbox. Before a read, the tenant's source tables are fingerprinted (row count and latest change); if it differs, that tenant's graph is rebuilt in one transaction. There is no incremental sync.
- Relationships as built: `ORDERED_FROM`, `SUBMITTED`, `REFERENCES`, `PAID_TO`, `PAID_INTO`, `ASSOCIATED_WITH`, `APPROVED` (employee to record), `BELONGS_TO`, `RAISED_BY`, `PARTY_TO`, `GOVERNED_BY`, `CLAIMED`, `INVESTIGATED_IN`. No `RELATED_TO`: there are no declared relationships to load.
- No `Transaction` nodes.
- A rebuild reads all of a tenant's records; this suits the demo's size, not millions of rows.
