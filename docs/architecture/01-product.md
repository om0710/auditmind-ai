# 1. Product Architecture

## What AuditMind AI is

A multi-tenant investigation platform for manufacturing procurement. It detects audit concerns in transactions, investigates them with specialised agents, and hands a human auditor a case in which every statement traces to a record or a document page.

It **does not** declare fraud, move money, or change source records.

## Users

| User | Main job in the product | Role |
|---|---|---|
| Internal Auditor | Opens and reviews cases, records decisions | Internal Auditor |
| Audit Manager | Assigns cases, decides high-severity and escalated cases | Audit Manager |
| Compliance Officer | Maintains policies and detection rules | Compliance Officer |
| Finance / Procurement Manager | Reads cases for their department, supplies missing documents | Read-only Reviewer (department scope) |
| Enterprise Administrator | Users, roles, data sources | Organization Admin |
| Platform operator | Creates and suspends organizations; no access to tenant data | Super Admin |

## Capability map

| Domain | Capabilities |
|---|---|
| Ingestion | Upload, parse, classify, extract, CSV/XLSX import |
| Monitoring | Rules and statistics on new records, alert triage |
| Investigation | Case creation, agent orchestration, evidence, verification loop |
| Intelligence | Vendor graph, contract and policy retrieval |
| Governance | Human review, audit trail, reports, evaluation |

## Core workflow

```mermaid
flowchart LR
  A[Ingest data] --> B[Extract and normalise] --> C[Monitor]
  C -->|alert| D[Case]
  M[Auditor starts manually] --> D
  D --> E[Agents investigate] --> F[Verify] --> G[Draft report]
  G --> H{Human review}
  H -->|approve or reject| I[Closed with audit trail]
  H -->|more evidence| E
  H -->|escalate| J[Audit Manager]
  J --> H
```

## Vocabulary

Used the same way in the database, API and UI.

| Term | Meaning |
|---|---|
| Alert | Output of one detection rule on one or more records |
| Case | A unit of investigation, created from alerts or by a person |
| Finding | A specific potential concern inside a case |
| Evidence | A pointer to a record or document passage, with its relation to a finding |
| Verdict | The verification result: `supported`, `contradicted`, `inconclusive` |
| Decision | The human outcome: `approve`, `reject`, `escalate`, `request_evidence` |

`approve` means the auditor accepts that the concern is valid. It never means fraud is established.

## Out of scope for version 1

Payment initiation, live ERP connectors (mock MCP server only), currency conversion (INR only; the currency code is still stored), mobile apps, fine-tuned models.
