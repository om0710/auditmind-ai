"""Measure retrieval on the seeded demo company: python -m app.evaluation.retrieval

The questions are worded differently from the documents. A result is relevant only if it is
from the expected file and contains the expected passage.
"""

import asyncio
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select, text

from app.database.session import dispose_engine, new_session, set_tenant
from app.models.records import DocumentChunk, Vendor
from app.rag import models, search

ROOT = Path(__file__).resolve().parents[3]

# (question, expected file without extension, passage, vendor code or None)
POLICY = [
    ("From what amount is a purchase order mandatory?", "POL-01", "purchase order is required"),
    ("Can we break one large buy into smaller ones to avoid sign-off?", "POL-01", "Splitting"),
    ("When does a purchase need sign-off before money goes out?", "POL-02",
     "require approval before"),
    ("What is the highest value a department head can authorise?", "POL-02",
     "Department Head may approve"),
    ("Who has to authorise very large purchases over 25 lakh?", "POL-02", "require a Director"),
    ("Is it allowed to pay one bill from a supplier two times?", "POL-03", "paid twice"),
    ("What must a bill agree with before it is accepted?", "POL-03", "match the purchase order"),
    ("Which bank account may a supplier be paid into?", "POL-04", "account on the vendor record"),
    ("What is the nightly cap for hotel stays?", "POL-05", "8,000 per night"),
    ("May an employee get reimbursed again for the same cost?", "POL-05", "claimed twice"),
    ("Two suppliers use one bank account, what should we do?", "POL-06",
     "sharing a bank account"),
    ("Can we pay for goods that never arrived?", "POL-07", "quantity received"),
    ("Do agreed contract prices apply to each order?", "POL-08", "Contract rates apply"),
    ("Should staff disclose a personal stake in a supplier?", "POL-09", "declare interests"),
    ("How many years do we keep purchasing files?", "POL-10", "eight years"),
    ("Which team is allowed to purchase software?", "POL-12", "Software licences"),
    ("How soon must urgent repair work be formalised?", "POL-14", "five working days"),
    ("Who is permitted to see full account numbers?", "POL-15", "shown masked"),
]
# Contract questions name the vendor by code; the name is filled in from the database.
CONTRACT = [
    ("Can {v} bill extra when diesel gets expensive?", "V002", "fuel surcharge"),
    ("Is there an agreed price rise in the second half of the year for {v}?", "V016",
     "rates increase"),
    ("Does {v} have a subsidiary that receives money in the same account?", "V012",
     "wholly owned"),
    ("How many days do we have to settle a bill from {v}?", "V001", "due within 30 days"),
    ("What happens if {v} delivers late?", "V005", "Late delivery"),
    ("Do charges outside the order from {v} need permission?", "V001", "written approval"),
    ("Are the prices agreed with {v} fixed?", "V017", "unit rates in the schedule are fixed"),
    ("What proof is needed before accepting goods from {v}?", "V015", "signed goods receipt"),
    ("What rate did we agree with {v} for each item?", "V003", "Schedule of unit rates"),
    ("When is payment to {v} due?", "V020", "due within 30 days"),
    ("Is there a late penalty in the {v} agreement?", "V009", "Late delivery"),
    ("Can {v} add charges without written consent?", "V022", "written approval"),
]


async def demo_tenant(session):
    row = (await session.execute(text(
        "SELECT * FROM auth_find_user('bpc.admin@example.com')"))).first()
    if row is None:
        raise SystemExit("Run `make seed process` first.")
    await set_tenant(session, row.tenant_id)
    return row.tenant_id


def _score(ranks: list[int | None]) -> dict:
    n = len(ranks)
    hit = {f"recall@{k}": round(sum(r is not None and r <= k for r in ranks) / n, 3)
           for k in (1, 3, 5)}
    return hit | {"mrr": round(sum(1 / r for r in ranks if r) / n, 3), "questions": n}


async def evaluate() -> dict:
    async with new_session() as session:
        tenant = await demo_tenant(session)
        chunks = await session.scalar(select(func.count()).select_from(DocumentChunk))
        vendors = {v.code: v for v in await session.scalars(select(Vendor))}
        cases = [(q, f, p, None, "policy") for q, f, p in POLICY]
        cases += [(q.format(v=vendors[code].name), f"CTR-2026-{int(code[1:]):03}", passage,
                   vendors[code].id, "contract") for q, code, passage in CONTRACT]
        results, misses = {}, {}
        # "filtered" is how an investigating agent searches: it knows the kind and vendor.
        for scope in ("open", "filtered"):
            for mode in search.MODES:
                ranks = []
                for question, file, passage, vendor_id, kind in cases:
                    narrow = {"kind": kind, "vendor_id": vendor_id} if scope == "filtered" else {}
                    hits = await search.search(session, tenant, question, 5, mode=mode, **narrow)
                    rank = next((i for i, h in enumerate(hits, 1)
                                 if h.document.filename.startswith(file)
                                 and passage in " ".join(h.chunk.text.split())), None)
                    ranks.append(rank)
                    if rank is None and mode == "hybrid_rerank":
                        misses.setdefault(scope, []).append(question)
                results[f"{scope}/{mode}"] = _score(ranks)
    await dispose_engine()
    return {"results": results, "missed_in_top5_hybrid_rerank": misses, "chunks_indexed": chunks}


def main() -> None:
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,  # noqa: S607
                            text=True, cwd=ROOT, check=False).stdout.strip() or "no git"
    report = {"measured_at": datetime.now(UTC).isoformat(timespec="seconds"), "commit": commit,
              "embedding_model": models.EMBEDDING_MODEL, "rerank_model": models.RERANK_MODEL,
              "note": "Synthetic documents; questions written by the system's own author."}
    report |= asyncio.run(evaluate())
    path = ROOT / "data" / "evaluation" / "reports" / "retrieval.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")
    for name, score in report["results"].items():
        print(f"{name:24} " + "  ".join(f"{k}={v}" for k, v in score.items()))
    print("misses:", json.dumps(report["missed_in_top5_hybrid_rerank"], indent=1))


if __name__ == "__main__":
    main()
