# 9. Evaluation Framework and Synthetic Data

## Dataset

A seeded generator builds one fictional manufacturer: 50 vendors, 5 departments, 100 employees, 200 invoices, 150 purchase orders, 200 payments, 30 contracts, 15 policies, 20 named investigation scenarios, plus real PDF, DOCX, XLSX and scanned-image files. Every record is marked demo data. The same seed gives the same data.

Labels are produced by the generator when it plants a case: expected alerts, findings, verdicts, evidence passages and amounts. Labels are stored apart and never visible to agents.

Scenarios include **traps** that look wrong but are fine (permitted freight charge, part payment, group companies sharing an account, approval in an amendment) and documents containing injected instructions.

## Splits

- **Development:** used to tune prompts and rules.
- **Held-out:** a different seed and unseen variants; used only for reported results.

## Metrics

| Metric | How it is measured |
|---|---|
| Invoice reconciliation accuracy | Matched status and difference equal to label |
| Duplicate detection precision, recall | Predicted pairs against labelled pairs |
| Policy violation detection | Precision and recall per requirement |
| False positive, false negative rate | Per finding type on labelled records |
| Evidence citation accuracy | Quote exists, and cited passage is in the labelled support set |
| Retrieval recall@k and MRR | Labelled query and passage pairs |
| Investigation completion rate | Cases reaching review without failed mandatory agents |
| Tool-call success rate | `tool_calls` table |
| Latency | p50 and p95 per case and per agent |
| Tokens and cost per case | `llm_calls` table |
| Human override rate | Decisions that disagree with verdicts (needs real reviewers) |

## Baselines

1. Rules only, no LLM.
2. Single LLM prompt with all case data.
3. Full system without the verifier.
4. Full system.
5. Retrieval: vector only, full-text only, hybrid, hybrid with reranker.

## Reporting

`make eval` writes a versioned report with git commit, model IDs, prompt versions, seed, counts, confidence intervals and every failed case. LLM runs are repeated to show variance. Only runs that actually happened are reported.

## Honest limits

- Twenty scenarios are few, so intervals will be wide; variants help, but are not independent.
- The same author writes the generator and the agents, so results will look better than on real company data. Every report will say this.
