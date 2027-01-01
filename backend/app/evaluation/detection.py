"""Score the monitoring rules and exposure figures against the demo labels.

python -m app.evaluation.detection   (needs `make seed process` first)

The rules and the data were written by the same author, so this shows the rules do what was
intended. It is not evidence of how they would do on real records.
"""

import asyncio
import json
import uuid
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from app.agents import monitoring, specialists
from app.agents.data import Records, load
from app.database.session import dispose_engine, new_session
from app.evaluation.retrieval import demo_tenant

ROOT = Path(__file__).resolve().parents[3]


def touched(records: Records, alert: monitoring.Alert) -> set[str]:
    ids: set[uuid.UUID] = set()
    for record_id in alert.record_ids:
        ids |= records.linked(record_id)
    return {str(i) for i in ids}


async def exposure(records: Records, alerts: list[monitoring.Alert]) -> Decimal:
    scope = {uuid.UUID(i) for a in alerts for i in touched(records, a)}
    ctx = specialists.Context(records, alerts, scope, None)
    specialists.seed_findings(ctx)
    await specialists.financial_analysis(ctx, None)
    return ctx.exposure


async def evaluate(labels: dict) -> dict:
    async with new_session() as session:
        tenant = await demo_tenant(session)
        records = await load(session, tenant)
    await dispose_engine()
    alerts, errors = monitoring.run_rules(records)
    scenarios = labels["scenarios"]
    # A scenario "owns" its records; vendor alerts are matched through the records' vendors.
    owned = []
    for s in scenarios:
        ids = set(s["record_ids"])
        vendors = {records.vendor_of(uuid.UUID(i)) for i in ids} - {None}
        owned.append((s, ids, {str(v) for v in vendors}))

    hits, unlabelled = {s["id"]: set() for s in scenarios}, Counter()
    matched: dict[str, list] = {s["id"]: [] for s in scenarios}
    for alert in alerts:
        keys = touched(records, alert)
        owners = [s for s, ids, vendors in owned
                  if keys & (vendors if alert.rule_id == "SHARED_ACCOUNT" else ids)]
        for s in owners:
            matched[s["id"]].append(alert)
            hits[s["id"]].add(alert.rule_id)
        if not any(alert.rule_id in s["expected_signals"] for s in owners):
            unlabelled[alert.rule_id] += 1

    rules = {}
    for name in monitoring.RULES:
        expected = [s for s in scenarios if name in s["expected_signals"]]
        found = sum(name in hits[s["id"]] for s in expected)
        rules[name] = {"expected_scenarios": len(expected), "found": found,
                       "alerts_total": sum(a.rule_id == name for a in alerts),
                       "alerts_not_in_labels": unlabelled[name]}
    wanted = sum(r["expected_scenarios"] for r in rules.values())
    figures = []
    for s in scenarios:
        value = await exposure(records, matched[s["id"]]) if matched[s["id"]] else Decimal(0)
        figures.append({"scenario": s["id"], "expected": s["exposure"], "computed": str(value),
                        "match": value == Decimal(s["exposure"])})
    return {
        "recall": round(sum(r["found"] for r in rules.values()) / wanted, 3),
        "alerts": len(alerts), "alerts_not_in_labels": sum(unlabelled.values()),
        "rule_errors": errors, "per_rule": rules,
        "exposure_exact_matches": sum(f["match"] for f in figures),
        "exposure": figures}


def main() -> None:
    labels = json.loads((ROOT / "data" / "evaluation" / "labels-seed42.json").read_text())
    report = {"measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
              "note": "Synthetic data; rules written by the data's author. No model involved."}
    report |= asyncio.run(evaluate(labels))
    path = ROOT / "data" / "evaluation" / "reports" / "detection.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "exposure"}, indent=1))
    print("exposure mismatches:", [f for f in report["exposure"] if not f["match"]])


if __name__ == "__main__":
    main()
