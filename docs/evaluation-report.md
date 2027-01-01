# Evaluation and security report (Phase 8)

Measured 30 December 2026 on one laptop. Synthetic data only. **The language model never ran**, so nothing here says anything about its quality. The project is not a Git repository, so results are not tied to a commit.

Reproduce with `make eval` (benchmark and investigations) and `python -m app.evaluation.retrieval`, `.ocr`, `.detection` from `backend/`. Raw reports, including every failed case, are in `data/evaluation/reports/`.

## Detection

Development data is seed 42. Held-out data is (a) five unseen seeds of the same 20 scenarios and (b) 17 variants written after the rules. The naive baseline is three exact-match queries. Intervals are 95% Wilson.

| Measure | Rules, development | Rules, unseen seeds | Naive, unseen seeds |
|---|---|---|---|
| Labelled signals found | 21/21 | 105/105 (0.97–1.00) | 30/105 (0.21–0.38) |
| Alerts that are in the labels | 21/23 | 105/125 (0.77–0.89) | 30/30 |
| Legitimate scenarios that still raised an alert | 3/4 | 15/20 | 5/20 |
| Exposure exactly right | 18/20 | 90/100 | 50/100 |

| Variants | Rules | Naive |
|---|---|---|
| New problems found | **2/11** (0.05–0.48) | 1/11 |
| False alarms on legitimate cases | 1/6 | 1/6 |

**Read the variants, not the 100%.** The unseen seeds reuse the templates the rules were built against, so they mostly show the rules are stable. On situations the rules were not built for, they miss most.

Missed: duplicate under a new invoice number; duplicate resubmitted after two months; two invoices that together exceed an order; purchase split over ten days; split into 70% pieces; approval dated after payment; payment to an account not on the vendor record; two vendors with one tax ID; short delivery billed across two invoices. False alarm: an identical monthly retainer is reported as a duplicate invoice and payment.

The rules were not changed to fix these, so the variants remain a fair test. If they are fixed, new variants are needed to measure again.

One method change was made after the first run: background records of the variants' vendors are now removed, because one of them had caused a detection (3/11 became 2/11) and another a false alarm (2/6 became 1/6). Expected answers were not changed.

### By finding type, unseen seeds

Every type found all its labelled signals. Alerts outside the labels (not necessarily wrong; background data was not reviewed): `AMOUNT_OUTLIER` 10 of 15, `NO_APPROVAL` 5 of 15, `QTY_MISMATCH` 5 of 10. All other types: none.

## Investigations (19 cases, model off, graph off)

| Measure | Result |
|---|---|
| Completed with no failed agent | 19/19 |
| Tool calls that succeeded | 62/72; all 10 failures are the graph lookup with the graph switched off |
| Labelled records shown as verified evidence | 54/66 |
| Time per case | median 351 ms, p95 846 ms |
| Monitoring run | 151 ms |
| Slowest agents (median) | contract 432 ms, policy 110 ms |

The 12 missing records are in the two shared-bank-account scenarios (S11, S12): the case shows the vendors but not their orders, invoices and payments. A reviewer has to open the vendor to see the money involved.

Verdict accuracy is not reported: with the model off every finding stays "inconclusive".

## Retrieval and OCR

Retrieval, 30 questions over 466 passages, open search: recall@5 is 0.90 for vectors, 0.50 for full text, 0.80 for both fused and 0.90 for fused and reranked; MRR is 0.84, 0.35, 0.60 and 0.87.

OCR, 200 rendered invoices, exact match: invoice number 71% clean and 55% degraded; total 99% and 89%.

## Security

`tests/test_security.py` walks every published endpoint, so new ones are covered automatically:

- without a session every one returns 401;
- a second organization gets 403 or 404 for every record ID, and empty lists;
- a read-only reviewer can change nothing;
- planted instructions (an uploaded scan and a hostile vendor name) stay inside the untrusted-data tags, and a scripted model that obeys them cannot clear a finding or approve a case;
- oversized requests are refused and signed-in floods are limited.

### Found and fixed

| Severity | Problem | Fix |
|---|---|---|
| High | A request body of any size was accepted and parsed before the upload size check ran | Refused while arriving, with or without a declared length |
| Medium | Vendor names and other record values went into model prompts with their line breaks and tags intact | Flattened and neutralised |
| Medium | No rate limit once signed in | 600 requests per minute per user |
| Low | The planted-instruction warning matched only the demo's own wording | Broader pattern; still only a warning |
| Low | API responses could be cached; web pages had no content security policy | `no-store`; a policy covering framing, objects, base URI and form targets (scripts are not restricted) |
| Low | Failed tool calls were not recorded | Every attempt is recorded |

### Still open (claimed in the design, not true yet)

- Reading sensitive records is not audit-logged, except document downloads.
- Agent tool calls are stored with each agent run, not in the hash-chained audit log.
- No secret scanning and no Python dependency audit in CI. `npm audit` was added and found 0 vulnerabilities when run here; CI itself has never run.
- Rate limits are per user and address, not per organization; spending is capped per investigation only.
- Behind the web app all users share one address for sign-in limits unless a trusted reverse proxy is configured. (Phase 9 also fixed a way to avoid those limits; see the [readiness review](production-readiness.md).)
- No malware scanner.
- This was a review by the author of the code, not an independent penetration test.

## Not measured

Single-prompt baseline, full system with and without the verifier, verdict and quote accuracy, tokens and cost, human override rate, separate precision and recall per policy requirement, latency under load, and latency with the model on.

## Limits

One person wrote the data, the rules, the labels and the variants. Twenty templates are few, and repeating them over seeds does not give independent samples, so those intervals are too narrow. Real documents and records will do worse.
