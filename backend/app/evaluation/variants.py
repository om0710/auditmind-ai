"""Held-out variants: situations the rules were not developed against.

Each adds records for otherwise ordinary vendors and states the right answer beforehand:
the rules that would be a correct detection, or none when there is nothing to report.
Expected answers must not be edited to suit the results.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.demo.generator import GST, Builder, money

VENDOR = 42  # an ordinary vendor with no contract; its usual bills are small
OTHER = 45
DAY = date(2026, 6, 15)


@dataclass
class Variant:
    name: str
    expected: set[str]  # empty: nothing should be reported
    build: Callable[[Builder], list[dict]]


def _later(days: int) -> date:
    return DAY + timedelta(days=days)


def _order(b: Builder, amount: int, day: date = DAY, vendor: int = VENDOR, **options) -> dict:
    """One line whose total with GST is about `amount`."""
    return b.order(vendor, day, [("Test item", 1, money(Decimal(amount) / (1 + GST)))],
                   **options)


def _bill(b: Builder, po: dict, days: int = 5, vendor: int = VENDOR, **options) -> dict:
    return b.invoice(vendor, _later(days), po["lines"], po, **options)


def _paid(b: Builder, invoice: dict, days: int = 30) -> dict:
    return b.pay(invoice, _later(days))


def dup_punctuation(b):
    po = _order(b, 41_300)
    first = _bill(b, po, number="QA/55-10")
    again = _bill(b, po, 9, number="QA-5510")
    return [po, first, again, _paid(b, first)]


def dup_new_number(b):
    po = _order(b, 42_400)
    first = _bill(b, po, number="QA-771")
    again = _bill(b, po, 8, number="SUP/2026/0098")
    return [po, first, again, _paid(b, first), _paid(b, again, 37)]


def dup_after_two_months(b):
    po = _order(b, 43_500)
    first = _bill(b, po, number="QB-1201")
    again = _bill(b, po, 65, number="QB-1201A")
    return [po, first, again, _paid(b, first)]


def monthly_retainer(b):
    records = []
    for month, number in ((0, "RET-0601"), (30, "RET-0701")):
        po = _order(b, 44_600, _later(month))
        invoice = _bill(b, po, month + 5, number=number)
        records += [po, invoice, _paid(b, invoice, month + 25)]
    return records


def rounding_difference(b):
    po = _order(b, 45_700)
    invoice = b.invoice(VENDOR, _later(5), po["lines"], po, extra=Decimal("150.00"))
    return [po, invoice, _paid(b, invoice)]


def slightly_over_order(b):
    po = _order(b, 46_800)
    invoice = b.invoice(VENDOR, _later(5), po["lines"], po, extra=Decimal("900.00"))
    return [po, invoice, _paid(b, invoice)]


def two_invoices_over_order(b):
    po = _order(b, 47_900)
    part = [("Test item", 1, money(Decimal(30_000) / (1 + GST)))]
    first = b.invoice(VENDOR, _later(5), part, po, number="QC-1")
    second = b.invoice(VENDOR, _later(12), part, po, number="ZX-990")
    return [po, first, second, _paid(b, first), _paid(b, second, 37)]


def split_over_ten_days(b):
    return [_order(b, 90_000 + n * 700, _later(n * 5)) for n in range(3)]


def split_at_seventy_percent(b):
    return [_order(b, 70_000 + n * 700, _later(n)) for n in range(4)]


def approved_after_payment(b):
    po = _order(b, 180_000, approve=False)
    invoice = _bill(b, po)
    b.data.add("approvals", key=f"APR-{po['key']}", po=po["key"],
               approver=b.approver(po["total"]), approved_on=_later(60),
               approved_amount=po["total"])
    return [po, invoice, _paid(b, invoice)]


def approved_before_payment(b):
    po = _order(b, 181_000)
    invoice = _bill(b, po)
    return [po, invoice, _paid(b, invoice)]


def paid_to_unknown_account(b):
    po = _order(b, 48_100)
    invoice = _bill(b, po)
    payment = _paid(b, invoice)
    payment["bank_account"] = "DEMO999999999"
    return [po, invoice, payment]


def shared_tax_id(b):
    b.vendors[OTHER]["tax_id"] = b.vendors[VENDOR]["tax_id"]
    records = []
    for vendor, amount in ((VENDOR, 49_200), (OTHER, 39_300)):
        po = _order(b, amount, vendor=vendor)
        invoice = _bill(b, po, vendor=vendor)
        records += [po, invoice, _paid(b, invoice)]
    return records


def short_delivery_billed_in_parts(b):
    po = b.order(VENDOR, DAY, [("Test item", 10, Decimal("3000.00"))], received=6)
    part = [("Test item", 5, Decimal("3000.00"))]
    first = b.invoice(VENDOR, _later(5), part, po, number="QD-1")
    second = b.invoice(VENDOR, _later(12), part, po, number="MM-482")
    return [po, first, second, _paid(b, first), _paid(b, second, 37)]


def part_payments_in_three(b):
    po = _order(b, 50_300)
    invoice = _bill(b, po)
    third = money(invoice["total"] / 3)
    return [po, invoice, b.pay(invoice, _later(20), third), b.pay(invoice, _later(30), third),
            b.pay(invoice, _later(40), invoice["total"] - 2 * third)]


def hotel_at_the_limit(b):
    return [b.claim("E007", "Hotel", "Hotel, one night, Nashik", DAY, money(8_000))]


def two_taxi_rides(b):
    return [b.claim("E008", "Travel", "Taxi to plant", _later(n), money(640)) for n in (0, 1)]


VARIANTS = [
    Variant("Duplicate with different punctuation", {"DUP_INVOICE"}, dup_punctuation),
    Variant("Duplicate under a new number, both paid", {"DUP_INVOICE", "DUP_PAYMENT",
                                                        "PO_MISMATCH"}, dup_new_number),
    Variant("Duplicate resubmitted after two months", {"DUP_INVOICE"}, dup_after_two_months),
    Variant("Identical monthly retainer (fine)", set(), monthly_retainer),
    Variant("Rounding difference within tolerance (fine)", set(), rounding_difference),
    Variant("Invoice 2 percent above its order", {"PO_MISMATCH"}, slightly_over_order),
    Variant("Two invoices that together exceed the order", {"PO_MISMATCH"},
            two_invoices_over_order),
    Variant("Purchase split over ten days", {"SPLIT_PURCHASE"}, split_over_ten_days),
    Variant("Purchase split into 70 percent pieces", {"SPLIT_PURCHASE"}, split_at_seventy_percent),
    Variant("Approval dated after the payment", {"NO_APPROVAL"}, approved_after_payment),
    Variant("Approved in time (fine)", set(), approved_before_payment),
    Variant("Payment to an account not on the vendor record", {"PAYMENT_ACCOUNT"},
            paid_to_unknown_account),
    Variant("Two vendors with one tax ID", {"SHARED_ACCOUNT", "SHARED_TAX_ID"}, shared_tax_id),
    Variant("Short delivery billed across two invoices", {"QTY_MISMATCH"},
            short_delivery_billed_in_parts),
    Variant("Invoice paid in three parts (fine)", set(), part_payments_in_three),
    Variant("Hotel claim exactly at the limit (fine)", set(), hotel_at_the_limit),
    Variant("Same taxi fare on two days (fine)", set(), two_taxi_rides),
]
