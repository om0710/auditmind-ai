"""The ground truth is only useful if the background data is really clean."""

import io
import statistics
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from app.demo import render
from app.demo.generator import APPROVAL_ABOVE, COUNTS, LIMITS, MARK, NON_PO_LIMIT, generate

data = generate(42)
rows = data.rows
scenario_keys = {k for s in data.scenarios for k in s["record_keys"]}


def outliers() -> set[str]:
    """AMOUNT_OUTLIER as designed: far from the median both statistically and in size."""
    by_vendor = defaultdict(list)
    for invoice in rows["invoices"]:
        by_vendor[invoice["vendor"]].append(invoice)
    found = set()
    for invoices in by_vendor.values():
        if len(invoices) < 8:
            continue
        totals = [float(i["total"]) for i in invoices]
        median = statistics.median(totals)
        mad = statistics.median(abs(t - median) for t in totals) or 1
        found |= {i["key"] for i, t in zip(invoices, totals, strict=True)
                  if t >= 2.5 * median and 0.6745 * (t - median) / mad > 3.5}
    return found


def clean(table: str) -> list[dict]:
    return [r for r in rows[table] if r["key"] not in scenario_keys]


def test_counts_match_the_specification():
    for table, expected in COUNTS.items():
        actual = len([d for d in data.documents if d["kind"] == "contract"]) \
            if table == "contracts" else len(rows[table])
        assert actual == expected, table
    assert len(data.scenarios) == 20
    assert 4 <= sum(not s["concern"] for s in data.scenarios) <= 10  # traps exist


def test_same_seed_gives_same_records_and_labels():
    again = generate(42)
    assert again.rows == data.rows and again.scenarios == data.scenarios
    assert again.documents == data.documents
    assert generate(43).rows["invoices"] != rows["invoices"]


def test_abc_scenario_has_the_stated_figures():
    case = data.scenarios[0]
    by_key = {r["key"]: r for table in rows.values() for r in table}
    order, invoice, payment = (by_key[k] for k in case["record_keys"])
    assert (order["total"], invoice["total"], payment["amount"]) == (600_000, 800_000, 800_000)
    assert case["exposure"] == Decimal("200000.00")
    assert not [a for a in rows["approvals"] if a["po"] == order["key"]]


def test_background_orders_are_fully_approved_received_and_billed_as_ordered():
    approvals = {a["po"]: a for a in rows["approvals"]}
    titles = {e["key"]: e["title"] for e in rows["employees"]}
    billed = defaultdict(Decimal)
    for invoice in rows["invoices"]:
        billed[invoice["po"]] += invoice["total"]
    for order in clean("purchase_orders"):
        assert billed[order["key"]] == order["total"], order["key"]
        if order["total"] > APPROVAL_ABOVE:
            limit = LIMITS[titles[approvals[order["key"]]["approver"]]]
            assert limit is None or order["total"] <= limit
        for n, (_, quantity, _price) in enumerate(order["lines"], 1):
            receipt = next(r for r in rows["goods_receipts"]
                           if r["po"] == order["key"] and r["line_no"] == n)
            assert receipt["quantity"] == quantity


def test_background_has_no_accidental_duplicates_overpayments_or_missing_references():
    invoices = clean("invoices")
    assert max(Counter((i["vendor"], i["total"]) for i in invoices).values()) == 1
    assert max(Counter((i["vendor"], i["number"]) for i in invoices).values()) == 1
    assert all(i["po"] or i["total"] < NON_PO_LIMIT for i in invoices)
    paid = defaultdict(Decimal)
    for payment in rows["payments"]:
        paid[payment["invoice"]] += payment["amount"]
    assert all(paid[i["key"]] <= i["total"] for i in invoices)


def test_background_has_no_accidental_amount_outliers_or_split_purchases():
    flagged = outliers()
    assert flagged - scenario_keys == set()
    large = next(s for s in data.scenarios if s["id"] == "S10")
    assert flagged & set(large["record_keys"]), "the planted outlier must still be detectable"

    orders = clean("purchase_orders")
    for limit in (Decimal(100_000), Decimal(500_000)):
        near = [o for o in orders if limit * Decimal("0.9") <= o["total"] <= limit]
        for order in near:
            cluster = [o for o in near if o["vendor"] == order["vendor"]
                       and abs(o["ordered_on"] - order["ordered_on"]) <= timedelta(days=7)]
            assert len(cluster) < 3


def test_only_the_scenario_vendors_share_bank_accounts():
    accounts = defaultdict(set)
    for vendor in rows["vendors"]:
        accounts[vendor["bank_account"]].add(vendor["code"])
    assert sorted(sorted(v) for v in accounts.values() if len(v) > 1) == [
        ["V011", "V021"], ["V012", "V013"]]


def test_evidence_quotes_exist_in_the_named_documents():
    text = {d["key"]: " ".join(d["lines"]) for d in data.documents}
    for scenario in data.scenarios:
        for item in scenario["evidence"]:
            assert item["quote"] in text[item["document"]], (scenario["id"], item)


def test_rendered_files_are_real_and_marked_as_demo():
    import docx

    for fmt in ("pdf", "docx", "png"):
        spec = next(d for d in data.documents if d["format"] == fmt)
        content = render.RENDERERS[fmt](spec["lines"])
        assert content[:4] in (b"%PDF", b"PK\x03\x04", b"\x89PNG")
    contract = next(d for d in data.documents if d["format"] == "docx")
    paragraphs = docx.Document(io.BytesIO(render.word(contract["lines"]))).paragraphs
    assert paragraphs[0].text == MARK
