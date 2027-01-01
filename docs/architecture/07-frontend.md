# 7. Frontend Information Architecture

Next.js App Router, TypeScript, Tailwind, shadcn/ui (Radix, accessible), Recharts, React Flow (`@xyflow/react`) for the graph, TanStack Query for server state. API types are generated from OpenAPI, so frontend and backend cannot silently disagree.

## Routes

| Navigation | Route | Main content | APIs |
|---|---|---|---|
| Overview | `/` | Six figures, trends, recent activity, vendor risk, department findings | dashboard |
| Transaction Monitoring | `/monitoring` | Alerts and transactions, filters, start investigation | alerts, transactions |
| Investigation Center | `/investigations` | Case table: status, severity, assignee | investigations |
| Workspace | `/investigations/[id]` | Tabs: summary, findings, evidence, financials, timeline, report | case, events |
| Vendors | `/vendors`, `/vendors/[id]` | Profile, history, relationships, past cases | vendors |
| Documents | `/documents`, `/documents/[id]` | Upload, status, extracted fields beside the page | documents, search |
| Knowledge Graph | `/graph` | Explore from an entity, maximum 3 hops, edge sources | vendor graph |
| Agent Activity | `/agents` | Live runs, tools, duration, failures, retries, tokens | agents, events |
| Evidence Workspace | `/evidence/[caseId]` | Findings list, source viewer with highlight, conflicts side by side | evidence, documents |
| Audit Reports | `/reports` | Versions, preview, download | reports |
| Approvals | `/approvals` | Queue and decision panel | approvals |
| Settings | `/settings` | Users, roles, rules, integrations status | users, settings |

Plus `/login`, and a permanent **Demo data** banner for synthetic tenants.

## Design system

- Neutral greys, one accent, colour used mainly for severity, always with a text label.
- One type scale, 4 px spacing grid, dense tables, sticky headers, light and dark.
- Shared components: `DataTable`, `StatTile`, `SeverityBadge`, `EvidenceCard`, `SourceViewer`, `AgentTimeline`, `DecisionDialog`, `MoneyValue` (opens the formula).
- Every view has loading, empty, error and no-permission states.
- Keyboard operable, visible focus, WCAG AA contrast, table alternative for the graph and charts.
- Desktop first; usable on tablet; on phones, review and approval work, the graph becomes a list.

## Acceptance rule

A control ships only when its API call works and an end-to-end test covers it. Unfinished features are absent, not disabled mock-ups. Metrics with no data show "no data", never a sample number.

## As built in Phase 7

- Routes: `/`, `/cases`, `/cases/[id]`, `/approvals`, `/vendors`, `/vendors/[id]`, `/records`, `/documents`, `/documents/[id]`, `/search`, `/users`, `/audit-log`, `/login`.
- The case page is the workspace and evidence viewer; agent activity is a tab there and a summary table on the overview.
- Not built: knowledge graph, audit report list and download, rules and integration settings, a separate monitoring page.
- No component or chart libraries: shared pieces are in `frontend/components/`. shadcn/ui, Recharts and TanStack Query were not installed.
- The acceptance rule's end-to-end browser tests are deferred (disk space). Controls were exercised by hand.
