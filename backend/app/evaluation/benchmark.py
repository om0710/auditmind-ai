"""Detection benchmark: python -m app.evaluation.benchmark

No database and no language model. Development data is seed 42. Held-out data is (a) the
same scenario templates generated with unseen seeds and (b) the variants in variants.py.
"""

import asyncio
import json
import math
import os
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused@localhost/unused")
os.environ.setdefault("JWT_SECRET", "benchmark-only-not-a-secret-000000000000")
os.environ.setdefault("DATA_ENCRYPTION_KEY", "benchmark-only-not-a-secret-000000000000")

from app.agents import monitoring, specialists  # noqa: E402
from app.demo import generator  # noqa: E402
from app.evaluation.memory import records_from  # noqa: E402
from app.evaluation.variants import OTHER, VARIANTS, VENDOR  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
DEVELOPMENT_SEED = 42
HELD_OUT_SEEDS = [101, 202, 303, 404, 505]
TENANT = uuid.UUID(int=1)


def interval(hits: int, total: int) -> list[float]:
    """95 percent Wilson interval."""
    if not total:
        return [0.0, 1.0]
    z, p = 1.96, hits / total
    middle = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return [round(max(0, middle - half), 3), round(min(1, middle + half), 3)]


def rate(hits: int, total: int) -> dict:
    return {"value": round(hits / total, 3) if total else None, "hits": hits, "of": total,
            "ci95": interval(hits, total)}


def naive(records) -> list[monitoring.Alert]:
    """Baseline: the obvious three queries, no tolerance, no fuzzy matching."""
    found = []

    def add(rule, ids):
        found.append(monitoring.Alert(rule, "high", ids, rule, "", ""))

    seen: dict = {}
    for i in records.invoices.values():
        key = (i.vendor_id, i.number)
        if key in seen:
            add("DUP_INVOICE", [seen[key], i.id])
        seen[key] = i.id
        order = records.orders.get(i.purchase_order_id)
        if order and i.total > order.total:
            add("PO_MISMATCH", [i.id, order.id])
    for o in records.orders.values():
        if o.total > 100_000 and o.id not in records.approvals:
            add("NO_APPROVAL", [o.id])
    return found


def touching(records, alerts, ids: set) -> list:
    """Alerts about these records, directly or through their purchase chain or vendor."""
    matched = []
    for alert in alerts:
        keys = set().union(*(records.linked(i) for i in alert.record_ids))
        if alert.rule_id.startswith("SHARED"):
            keys = set(alert.record_ids)
            if keys & {records.vendor_of(i) for i in ids}:
                matched.append(alert)
        elif keys & ids:
            matched.append(alert)
    return matched


async def exposure(records, alerts) -> Decimal:
    scope = {i for a in alerts for x in a.record_ids for i in records.linked(x)}
    ctx = specialists.Context(records, alerts, scope, None)
    specialists.seed_findings(ctx)
    await specialists.financial_analysis(ctx, None)
    return ctx.exposure


async def scenarios(seed: int, detect) -> dict:
    data = generator.generate(seed)
    records, ids = await records_from(data, TENANT)
    started = time.perf_counter()
    alerts = detect(records)
    elapsed = time.perf_counter() - started
    wanted = found = exact = clean = clean_flagged = 0
    failures, matched_alerts = [], set()
    # per rule: found, wanted, alerts in labels, alerts raised
    by_type = {r: [0, 0, 0, 0] for r in sorted({a.rule_id for a in alerts})}
    for s in data.scenarios:
        own = {ids[k] for k in s["record_keys"]}
        matched = touching(records, alerts, own)
        matched_alerts |= {a.fingerprint for a in matched if a.rule_id in s["expected_signals"]}
        fired = {a.rule_id for a in matched}
        wanted += len(s["expected_signals"])
        found += len(fired & set(s["expected_signals"]))
        for rule in s["expected_signals"]:
            counts = by_type.setdefault(rule, [0, 0, 0, 0])
            counts[0] += rule in fired
            counts[1] += 1
        if missed := set(s["expected_signals"]) - fired:
            failures.append(f"seed {seed} {s['id']}: missed {sorted(missed)}")
        computed = await exposure(records, matched) if matched else Decimal(0)
        if computed == s["exposure"]:
            exact += 1
        else:
            failures.append(f"seed {seed} {s['id']}: exposure {computed}, expected {s['exposure']}")
        if not s["concern"]:
            clean += 1
            clean_flagged += bool(matched)
    for a in alerts:
        by_type[a.rule_id][2] += a.fingerprint in matched_alerts
        by_type[a.rule_id][3] += 1
    return {"by_type": by_type, "wanted": wanted, "found": found, "alerts": len(alerts),
            "in_labels": len(matched_alerts), "exact": exact, "scenarios": len(data.scenarios),
            "clean": clean, "clean_flagged": clean_flagged, "seconds": elapsed,
            "failures": failures}


def builder(seed: int) -> generator.Builder:
    b = generator.Builder(seed)
    for step in (b.master, b.contracts, b.policies, b.scenarios, b.background):
        step()
    return b


def isolate(b: generator.Builder, vendors: set[str]) -> None:
    """Remove these vendors' ordinary records, so only the variant's records decide it."""
    rows = b.data.rows
    orders = {r["number"] for r in rows["purchase_orders"] if r["vendor"] in vendors}
    rows["purchase_orders"] = [r for r in rows["purchase_orders"] if r["vendor"] not in vendors]
    for table in ("invoices", "payments"):
        rows[table] = [r for r in rows[table] if r["vendor"] not in vendors]
    for table in ("goods_receipts", "approvals"):
        rows[table] = [r for r in rows[table] if r["po"] not in orders]


async def variants(detect) -> list[dict]:
    results = []
    for variant in VARIANTS:
        b = builder(DEVELOPMENT_SEED)
        isolate(b, {f"V{VENDOR:03}", f"V{OTHER:03}"})
        added = variant.build(b)
        records, ids = await records_from(b.data, TENANT)
        own = {ids[r["key"]] for r in added}
        fired = {a.rule_id for a in touching(records, detect(records), own)}
        results.append({"name": variant.name, "expected": sorted(variant.expected),
                        "fired": sorted(fired),
                        "correct": bool(fired & variant.expected) if variant.expected
                        else not fired})
    return results


def summarise(runs: list[dict]) -> dict:
    total = {k: sum(r[k] for r in runs) for k in runs[0] if k not in ("failures", "by_type")}
    rules = sorted({rule for r in runs for rule in r["by_type"]})
    types = {rule: [sum(r["by_type"].get(rule, [0] * 4)[i] for r in runs) for i in range(4)]
             for rule in rules}
    return {
        "expected_signal_recall": rate(total["found"], total["wanted"]),
        # Alerts outside the labels are not all wrong: background data was not reviewed.
        "alerts_that_are_in_labels": rate(total["in_labels"], total["alerts"]),
        "fine_scenarios_that_raised_an_alert": rate(total["clean_flagged"], total["clean"]),
        "exposure_exact": rate(total["exact"], total["scenarios"]),
        "per_finding_type": {rule: {"recall": rate(c[0], c[1]),
                                    "alerts_in_labels": rate(c[2], c[3])}
                             for rule, c in types.items()},
        "mean_rule_seconds": round(total["seconds"] / len(runs), 4),
        "failures": [f for r in runs for f in r["failures"]]}


def variant_summary(results: list[dict]) -> dict:
    problems = [r for r in results if r["expected"]]
    fine = [r for r in results if not r["expected"]]
    return {"recall_on_new_problems": rate(sum(r["correct"] for r in problems), len(problems)),
            "false_alarms_on_fine_cases": rate(sum(not r["correct"] for r in fine), len(fine)),
            "cases": results}


async def run() -> dict:
    systems = {"rules": lambda r: monitoring.run_rules(r)[0], "naive_baseline": naive}
    report = {}
    for name, detect in systems.items():
        report[name] = {
            "development_seed_42": summarise([await scenarios(DEVELOPMENT_SEED, detect)]),
            "held_out_seeds": summarise([await scenarios(s, detect) for s in HELD_OUT_SEEDS]),
            "held_out_variants": variant_summary(await variants(detect))}
    return report


def main() -> None:
    header = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "rules_version": monitoring.VERSION, "model": None,
        "held_out_seeds": HELD_OUT_SEEDS,
        "limits": "Synthetic data. The rules and the data have one author, who also wrote the "
                  "variants. Seeds repeat the same 20 templates, so their runs are not "
                  "independent and the intervals are too narrow. No model was involved.",
        "method_change": "After the first run, variant vendors were stripped of background "
                         "records, because one background order had caused a detection. "
                         "Expected answers were not changed.",
        "not_measured": ["single-prompt baseline", "full system without verifier",
                         "full system with model", "verdict accuracy", "quote accuracy",
                         "tokens and cost", "human override rate"]}
    report = header | asyncio.run(run())
    path = ROOT / "data" / "evaluation" / "reports" / "benchmark.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    for system in ("rules", "naive_baseline"):
        print(f"== {system}")
        for split, result in report[system].items():
            print(split, {k: (v["value"], f"{v['hits']}/{v['of']}") for k, v in result.items()
                          if isinstance(v, dict) and "value" in v})
    print("held-out failures:", report["rules"]["held_out_seeds"]["failures"][:12])
    for case in report["rules"]["held_out_variants"]["cases"]:
        print("ok  " if case["correct"] else "MISS", case["name"], case["fired"])


if __name__ == "__main__":
    main()
