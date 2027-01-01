# Demo guide (about 5 minutes)

All data is fictional. The language model is off unless you turn it on, so say that in the demo.

Prepare: follow "Run locally" in the README, then `make seed` and `make process`. Keep `make api`, `make web` and `make investigator` running. Open http://localhost:3000; there is no sign-in, you act as the demo audit manager.

1. **Problems → Look for new problems.** 13 rules open cases. Point out that a case is a concern to check, not a finding of wrongdoing.
2. **Open the ABC Technologies case.** An ₹8,00,000 invoice against a ₹6,00,000 order, paid with no approval: ₹2,00,000 potential exposure.
3. **Check this problem.** Show "What happened when" and "Who checked", then open a proof to see the underlying record. The arithmetic is done by code, not by a model.
4. **Review.** Show that the run has paused. Answer "Yes", "No" or "Look again"; "No" needs a reason.
5. **Who is linked.** From a vendor that shares a bank account, show the connection (needs Neo4j: `make graph-db`).
6. **Search files.** Ask a policy question and open the cited passage.
7. **History.** Show the recorded actions and the integrity check.

Be ready to say:

- The model-based parts (reading documents, judging clauses, verification, written summary) have only run against a scripted test double. Every finding stays "inconclusive" without the model.
- The rules find the scenarios they were built for, but only 2 of 11 new situations. See the [evaluation report](evaluation-report.md).
- It has not been deployed. The Docker stack has run only on a laptop.
