# 4. LangGraph Workflow

## State diagram

```mermaid
stateDiagram-v2
  [*] --> validate
  validate --> failed : invalid input
  validate --> monitor
  monitor --> supervisor
  supervisor --> invoice
  supervisor --> contract
  supervisor --> policy
  supervisor --> vendor
  invoice --> join
  contract --> join
  policy --> join
  vendor --> join
  join --> evidence
  evidence --> financial
  financial --> verify
  verify --> supervisor : follow-ups and rounds left
  verify --> report : ready or rounds exhausted
  report --> human_review
  human_review --> supervisor : request evidence
  human_review --> human_review : escalate to manager
  human_review --> close : approve or reject
  close --> [*]
  failed --> [*]
```

## Shared state

```python
class InvestigationState(TypedDict):
    investigation_id: str
    tenant_id: str                      # from the case row, immutable
    case_type: CaseType
    transaction_ids: list[str]
    vendor_ids: list[str]
    document_ids: list[str]
    investigation_objective: str
    plan: RoutingPlan
    initial_findings: list[str]         # IDs
    invoice_analysis: ResultRef | None
    contract_analysis: ResultRef | None
    policy_analysis: ResultRef | None
    vendor_analysis: ResultRef | None
    evidence_records: Annotated[list[str], add_unique]
    financial_analysis: ResultRef | None
    investigation_findings: Annotated[list[str], add_unique]
    contradictions: Annotated[list[Contradiction], merge_by_id]
    missing_evidence: Annotated[list[MissingItem], merge_by_id]
    confidence_assessments: dict[str, str]
    agent_execution_history: Annotated[list[RunRef], operator.add]
    follow_ups: list[FollowUpRequest]
    retry_count: dict[str, int]
    verification_round: int
    human_review_status: str
    final_report: str | None
    case_status: CaseStatus
```

Fields written by parallel branches have reducers. Without them LangGraph rejects concurrent updates to the same key. Large results stay in Postgres; state carries references, so checkpoints stay small.

## How the supervisor routes

Routing is **rules first**. An LLM planner may only add work.

1. The rule table gives the mandatory agents for the case type and alerts.

| Trigger | Mandatory specialists |
|---|---|
| `PO_MISMATCH` | invoice, contract, policy, vendor |
| `DUP_INVOICE`, `DUP_PAYMENT` | invoice, vendor |
| `NO_APPROVAL`, `OVER_THRESHOLD` | policy |
| `SPLIT_PURCHASE` | policy, vendor |
| `NO_REFERENCE` | invoice, policy |
| `AMOUNT_OUTLIER` | vendor, invoice |
| Vendor risk case | vendor, contract |
| Expense violation | policy |

2. For manual cases with a free-text objective, the planner returns `{add_agents[], reason}` from an allowed list. It cannot remove a mandatory agent.
3. Preconditions are checked. No invoice means invoice analysis is `not_applicable`, with the reason recorded.
4. Selected specialists run in parallel using `Send`. Each gets its own narrow task.
5. On a follow-up round only the requested agents run, with the verifier's question.

Evidence collection, financial analysis, verification and report always run. This makes routing testable: the same case gives the same mandatory plan every time.

**Ordering inside the parallel step:** specialists do not depend on each other in round one. When contract or policy needs an invoice discrepancy, `monitor` has already supplied it from deterministic rules.

## Conditional routing after verification

```mermaid
flowchart TD
  V[verify] --> A{Open follow-ups?}
  A -->|yes| B{Round below 2 and budget left?}
  B -->|yes| S[supervisor runs requested agents]
  B -->|no| H[mark inconclusive, flag for human]
  A -->|no| R[report]
  H --> R
```

Contradictions always pass through `verify`. Nothing is ever classified as confirmed by the graph; only a person records a decision.

## Loop and cost bounds

- At most 2 verification rounds, plus at most 3 human "request evidence" cycles.
- `recursion_limit` as a backstop.
- Per-case token budget and wall-clock limit; when reached, the graph goes to the report with "investigation incomplete".

## Durability

| Requirement | Implementation |
|---|---|
| Checkpointing | `AsyncPostgresSaver`, `thread_id` = case ID; access only through a service that checks the tenant first |
| Resume after crash | A sweeper finds `running` cases with a stale heartbeat and re-invokes the thread; finished nodes are not repeated |
| Idempotency | `agent_runs` unique on (case, node, round, input hash); findings upsert by fingerprint |
| One runner per case | Postgres advisory lock |
| Retries | Node retry policy for transient errors only |
| Timeouts | Per tool, per LLM call and per node |
| Error recovery | A failed specialist yields a `failed` result and the graph continues; validation or database failure moves the case to `failed`, restartable |

## Human in the loop

`human_review` calls `interrupt()`. The graph is persisted and no process waits. The approvals API stores the decision in Postgres, then enqueues `Command(resume=...)`.

A node runs again from its start when resumed, so it performs **no side effects before the interrupt**. The approval request is created by the node before it.

| Decision | Effect |
|---|---|
| `approve` | Final report version with decision; case closed |
| `reject` | Dismissal reason required; case closed; kept for evaluation |
| `escalate` | New approval request for an Audit Manager; graph stays paused |
| `request_evidence` | Comment becomes follow-up requests; back to supervisor |

## MCP use

Agents reach "enterprise system" data through the MCP client, against the local mock server: `search_vendor`, `get_vendor_transactions`, `get_invoice_details`, `get_purchase_order`, `get_payment_history`, `search_contract`, `search_policy`, `retrieve_evidence`, `create_investigation_case`, `generate_audit_report`.

The server takes tenant and permissions from the authenticated token, never from tool arguments. Every call is logged. The first eight are read-only. The last two write only AuditMind's own records, never an external system, and are not given to investigating agents.

## As built in Phase 5

Where this differs from the design above, this section describes the code (`backend/app/orchestration/`).

- Routing is the rule table only. There is no LLM planner and no manual case with a free-text objective.
- Follow-ups come from the verifier (model only) or from a person's "request more evidence". At most 2 verification passes per cycle and 3 human requests.
- State carries the findings themselves as JSON, not references.
- Thread ID is `<tenant>:<investigation>`, so checkpoint tables have row-level security. A case can be investigated again, each time on a new thread.
- A worker (`app.workers.investigations`) claims queued runs. A run whose heartbeat is 60 s old is taken over. A Postgres advisory lock keeps one runner per investigation. After 3 failed attempts the case is marked failed.
- `agent_runs` is unique on (investigation, agent, round), so a repeated node records nothing twice.
- Escalation is handled by the approvals API; the graph stays paused.
- A token budget per investigation switches the model off when reached. There is no overall wall-clock limit beyond the per-agent ones.
- Not built: MCP client and mock server.
