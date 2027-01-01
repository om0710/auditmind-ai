"""End-to-end measurement over every case. Slow, so it runs only for `make eval`."""

import json
import os
import statistics
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.test_investigations import seeded, work

pytestmark = pytest.mark.skipif(not os.environ.get("BENCHMARK"), reason="run with make eval")
ROOT = Path(__file__).resolve().parents[2]


def percentiles(values: list[float]) -> dict:
    ordered = sorted(values)
    return {"n": len(ordered), "p50": round(statistics.median(ordered), 1),
            "p95": round(ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))], 1)}


async def test_investigate_every_case(make_client):
    client, _, data, _ = await seeded(make_client)
    started = time.perf_counter()
    monitoring = (await client.post("/api/monitoring/run")).json()
    monitoring_ms = (time.perf_counter() - started) * 1000
    cases = (await client.get("/api/cases")).json()["items"]

    details, case_ms = [], []
    for case in cases:  # one at a time, so each duration is one investigation
        assert (await client.post(f"/api/cases/{case['id']}/investigate")).status_code == 202
        started = time.perf_counter()
        await work()
        case_ms.append((time.perf_counter() - started) * 1000)
        details.append((await client.get(f"/api/cases/{case['id']}")).json())

    agents, calls, failed_runs = defaultdict(list), [], 0
    for detail in details:
        for run in detail["runs"]:
            agents[run["agent"]].append(run["duration_ms"])
            calls += run["tool_calls"]
            failed_runs += run["status"] == "failed"
    completed = sum(d["case"]["status"] == "awaiting_review"
                    and all(r["status"] != "failed" for r in d["runs"]) for d in details)

    # Evidence: are the records named in each label shown as verified evidence?
    number = {v["key"]: v.get("number") or v.get("reference")
              for table in ("invoices", "purchase_orders", "payments", "expense_claims")
              for v in data.rows[table]}
    labelled = shown = 0
    verified = [{e["label"] for r in d["runs"] if r["agent"] == "investigation_verification"
                 for f in r["result"]["data"]["findings"] for e in f["evidence"]
                 if e["relation"] == "verified"} for d in details]
    missing = []
    for s in data.scenarios:
        if not s["expected_signals"]:  # nothing to report, so no case and no evidence
            continue
        wanted = [number[k] for k in s["record_keys"]]
        best = max(verified, key=lambda labels: sum(
            any(label.endswith(f" {n}") for label in labels) for n in wanted))
        hit = [n for n in wanted if any(label.endswith(f" {n}") for label in best)]
        labelled, shown = labelled + len(wanted), shown + len(hit)
        if len(hit) < len(wanted):
            missing.append(f"{s['id']}: {sorted(set(wanted) - set(hit))}")

    report = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"), "model": None,
        "limits": "One run on one laptop, seed 42, throwaway database, one case at a time, "
                  "language model off, knowledge graph off.",
        "cases": len(cases), "alerts": monitoring["alerts_found"],
        "cases_completed_without_failed_agent": completed,
        "failed_agent_runs": failed_runs,
        "tool_calls": len(calls), "tool_calls_succeeded": sum(c["ok"] for c in calls),
        "failed_tool_calls": dict(Counter(f"{c['tool']}: {c['error']}"
                                          for c in calls if not c["ok"])),
        "model_tokens": 0,
        "labelled_records_shown_as_verified_evidence": {"shown": shown, "of": labelled,
                                                        "missing": missing},
        "monitoring_ms": round(monitoring_ms),
        "case_ms": percentiles(case_ms),
        "agent_ms": {a: percentiles(v) for a, v in sorted(agents.items())}}
    path = ROOT / "data" / "evaluation" / "reports" / "investigations.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
