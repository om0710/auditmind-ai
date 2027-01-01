"""Agent 1: rules and statistics only. It raises signals and interprets nothing."""

import re
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from itertools import combinations
from statistics import median

from app.agents.data import Records

VERSION = "1.0"


@dataclass(frozen=True)
class Config:
    """Defaults. Per-organization settings are not built yet."""

    approval_above: Decimal = Decimal(100_000)
    non_po_limit: Decimal = Decimal(50_000)
    tolerance: Decimal = Decimal("0.01")  # of the order total
    duplicate_days: int = 30
    split_days: int = 7
    split_from: Decimal = Decimal("0.80")  # of approval_above
    split_count: int = 3
    outlier_z: float = 3.5
    outlier_times_median: float = 2.5
    outlier_history: int = 8


@dataclass
class Alert:
    rule_id: str
    severity: str
    record_ids: list[uuid.UUID]
    title: str
    observed: str
    expected: str
    amount: Decimal = Decimal(0)

    @property
    def fingerprint(self) -> str:
        return f"{self.rule_id}:" + ",".join(sorted(str(i) for i in self.record_ids))


def inr(value: Decimal) -> str:
    return f"INR {value:,.2f}"


def contract_rates(records: Records, contract_id: uuid.UUID) -> dict[str, tuple[Decimal, str]]:
    """item -> (rate, chunk id), read from the schedule in the contract text."""
    contract = records.contracts.get(contract_id)
    rates = {}
    for chunk in records.chunks.get(contract.document_id if contract else None, []):
        for item, rate in re.findall(r"-\s+([^:\n|]+):\s*([\d,]+\.\d{2})", chunk.text):
            rates[item.strip()] = (Decimal(rate.replace(",", "")), str(chunk.id))
    return rates


def nightly_hotel_limit(records: Records) -> Decimal | None:
    for policy in records.policies:
        for chunk in records.chunks.get(policy.document_id, []):
            found = re.search(r"hotel claim must not exceed INR ([\d,]+) per night", chunk.text)
            if found:
                return Decimal(found[1].replace(",", ""))
    return None


def dup_invoice(r: Records, c: Config):
    by_vendor = defaultdict(list)
    for invoice in r.invoices.values():
        by_vendor[invoice.vendor_id].append(invoice)
    for invoices in by_vendor.values():
        for a, b in combinations(sorted(invoices, key=lambda i: (i.issued_on, i.number)), 2):
            same_number = a.number_normalised == b.number_normalised
            similar = (a.total == b.total
                       and abs((b.issued_on - a.issued_on).days) <= c.duplicate_days
                       and SequenceMatcher(None, a.number_normalised,
                                           b.number_normalised).ratio() >= 0.8)
            if same_number or similar:
                yield Alert("DUP_INVOICE", "high", [a.id, b.id],
                            f"Invoices {a.number} and {b.number} look like duplicates",
                            f"{a.number} and {b.number}, both {inr(b.total)}",
                            "One invoice for one supply", b.total)


def dup_payment(r: Records, c: Config):
    for invoice in r.invoices.values():
        paid = r.paid(invoice.id)
        if paid > invoice.total * (1 + c.tolerance):
            payments = r.payments_by_invoice[invoice.id]
            yield Alert("DUP_PAYMENT", "high", [invoice.id, *(p.id for p in payments)],
                        f"Invoice {invoice.number} appears to be paid more than once",
                        f"Paid {inr(paid)}", f"Invoice total {inr(invoice.total)}",
                        paid - invoice.total)
    for found in dup_invoice(r, c):
        a, b = (r.invoices[i] for i in found.record_ids)
        if a.total == b.total and r.paid(a.id) >= a.total and r.paid(b.id) >= b.total:
            ids = [a.id, b.id] + [p.id for i in (a, b) for p in r.payments_by_invoice[i.id]]
            yield Alert("DUP_PAYMENT", "high", ids,
                        f"Both look-alike invoices {a.number} and {b.number} were paid",
                        f"Paid {inr(r.paid(a.id) + r.paid(b.id))}", inr(a.total), b.total)


def po_mismatch(r: Records, c: Config):
    for invoice in r.invoices.values():
        order = r.orders.get(invoice.purchase_order_id)
        if order and invoice.total > order.total * (1 + c.tolerance):
            yield Alert("PO_MISMATCH", "high", [invoice.id, order.id],
                        f"Invoice {invoice.number} is above purchase order {order.number}",
                        f"Invoiced {inr(invoice.total)}", f"Ordered {inr(order.total)}",
                        invoice.total - order.total)


def no_approval(r: Records, c: Config):
    for order in r.orders.values():
        if order.total > c.approval_above and order.id not in r.approvals:
            yield Alert("NO_APPROVAL", "high", [order.id],
                        f"No approval found for purchase order {order.number}",
                        f"{inr(order.total)}, no approval record",
                        f"Approval above {inr(c.approval_above)}", order.total)
    for invoice in r.invoices.values():
        if (invoice.purchase_order_id is None and invoice.total > c.approval_above
                and invoice.id not in r.approvals):
            yield Alert("NO_APPROVAL", "high", [invoice.id],
                        f"No approval found for invoice {invoice.number}",
                        f"{inr(invoice.total)}, no approval record",
                        f"Approval above {inr(c.approval_above)}", invoice.total)


def no_reference(r: Records, c: Config):
    for payment in r.payments.values():
        if payment.invoice_id is None:
            yield Alert("NO_REFERENCE", "high", [payment.id],
                        f"Payment {payment.reference} has no invoice",
                        f"{inr(payment.amount)} paid", "A payment refers to an invoice",
                        payment.amount)
    for invoice in r.invoices.values():
        if invoice.purchase_order_id is None and invoice.total > c.non_po_limit:
            yield Alert("NO_REFERENCE", "medium", [invoice.id],
                        f"Invoice {invoice.number} has no purchase order",
                        f"{inr(invoice.total)} without an order",
                        f"An order above {inr(c.non_po_limit)}", invoice.total)


def over_threshold(r: Records, c: Config):
    for target, approvals in r.approvals.items():
        for approval in approvals:
            title = r.employees[approval.approver_id].title
            limit = r.limits.get(title, Decimal(0))
            if limit is not None and approval.approved_amount > limit:
                yield Alert("OVER_THRESHOLD", "high", [target],
                            f"Approver's limit exceeded for {r.number(target).lower()}",
                            f"{title} approved {inr(approval.approved_amount)}",
                            f"{title} limit {inr(limit)}", approval.approved_amount)


def split_purchase(r: Records, c: Config):
    by_vendor = defaultdict(list)
    for order in r.orders.values():
        if c.approval_above * c.split_from <= order.total <= c.approval_above:
            by_vendor[order.vendor_id].append(order)
    for orders in by_vendor.values():
        orders.sort(key=lambda o: (o.ordered_on, o.number))
        start = 0
        while start < len(orders):
            group = [o for o in orders[start:]
                     if (o.ordered_on - orders[start].ordered_on).days <= c.split_days]
            if len(group) >= c.split_count:
                total = sum((o.total for o in group), Decimal(0))
                yield Alert("SPLIT_PURCHASE", "medium", [o.id for o in group],
                            f"{len(group)} orders just below the approval threshold",
                            f"{len(group)} orders totalling {inr(total)} within "
                            f"{c.split_days} days", "One order with approval", total)
                start += len(group)
            else:
                start += 1


def amount_outlier(r: Records, c: Config):
    history: dict[uuid.UUID, list[tuple[date, Decimal, uuid.UUID]]] = defaultdict(list)
    for p in r.payments.values():
        history[p.vendor_id].append((p.paid_on, p.amount, p.id))
    for items in history.values():
        if len(items) <= c.outlier_history:
            continue
        for _, amount, row_id in items:
            others = [float(a) for _, a, i in items if i != row_id]
            middle = median(others)
            spread = median(abs(a - middle) for a in others)
            if (spread and 0.6745 * (float(amount) - middle) / spread > c.outlier_z
                    and float(amount) >= c.outlier_times_median * middle):
                yield Alert("AMOUNT_OUTLIER", "medium", [row_id],
                            "Payment far above this vendor's usual amounts",
                            inr(amount), f"Typical payment about {inr(Decimal(round(middle)))}",
                            amount)


def shared_account(r: Records, c: Config):
    groups = defaultdict(set)
    for account in r.accounts:
        groups[account.account_hash].add(account.vendor_id)
    for vendors in groups.values():
        if len(vendors) > 1:
            names = sorted(r.vendors[v].name for v in vendors)
            yield Alert("SHARED_ACCOUNT", "high", sorted(vendors, key=str),
                        f"Vendors share a bank account: {', '.join(names)}",
                        f"{len(vendors)} vendors, one account", "One account per vendor")


def qty_mismatch(r: Records, c: Config):
    for invoice in r.invoices.values():
        order = r.orders.get(invoice.purchase_order_id)
        if not order:
            continue
        received = defaultdict(Decimal)
        for line in r.po_lines[order.id]:
            received[line.description] += sum(
                (g.quantity for g in r.receipts.get(line.id, [])), Decimal(0))
        for line in r.invoice_lines[invoice.id]:
            if line.description in received and line.quantity > received[line.description]:
                short = line.quantity - received[line.description]
                yield Alert("QTY_MISMATCH", "high", [invoice.id, order.id],
                            f"Invoice {invoice.number} bills more than was received",
                            f"Billed {line.quantity:g} {line.description}",
                            f"Received {received[line.description]:g}", short * line.unit_price)


def price_above_contract(r: Records, c: Config):
    for order in r.orders.values():
        rates = contract_rates(r, order.contract_id)
        for line in r.po_lines[order.id]:
            rate = rates.get(line.description, (None, ""))[0]
            if rate and line.unit_price > rate * (1 + c.tolerance / 10):
                yield Alert("PRICE_ABOVE_CONTRACT", "medium", [order.id],
                            f"Price on {order.number} is above the contract schedule",
                            f"{line.description} at {inr(line.unit_price)}",
                            f"Contract rate {inr(rate)}",
                            (line.unit_price - rate) * line.quantity)


def expense_limit(r: Records, c: Config):
    limit = nightly_hotel_limit(r)
    for claim in r.claims.values():
        if limit and claim.category == "Hotel" and claim.amount > limit:
            yield Alert("EXPENSE_LIMIT", "low", [claim.id],
                        f"Hotel claim {claim.number} is above the nightly limit",
                        inr(claim.amount), f"Limit {inr(limit)}", claim.amount - limit)


def dup_expense(r: Records, c: Config):
    groups = defaultdict(list)
    for claim in r.claims.values():
        groups[claim.employee_id, claim.amount, claim.spent_on, claim.description].append(claim)
    for claims in groups.values():
        if len(claims) > 1:
            yield Alert("DUP_EXPENSE", "medium", [x.id for x in claims],
                        "The same expense appears to be claimed more than once",
                        f"{len(claims)} claims of {inr(claims[0].amount)}", "One claim",
                        claims[0].amount * (len(claims) - 1))


RULES = {f.__name__.upper(): f for f in (
    dup_invoice, dup_payment, po_mismatch, no_approval, no_reference, over_threshold,
    split_purchase, amount_outlier, shared_account, qty_mismatch, price_above_contract,
    expense_limit, dup_expense)}


def run_rules(records: Records, config: Config | None = None) -> tuple[list[Alert], list[str]]:
    """(alerts, errors). A rule that fails is reported and does not stop the others."""
    config = config or Config()
    alerts: dict[str, Alert] = {}
    errors = []
    for name, rule in RULES.items():
        try:
            for alert in rule(records, config):
                alerts.setdefault(alert.fingerprint, alert)
        except Exception as exc:  # noqa: BLE001 - isolation between rules is the point
            errors.append(f"{name} failed: {type(exc).__name__}")
    return list(alerts.values()), errors


def clusters(records: Records, alerts: list[Alert]) -> list[list[Alert]]:
    """Group alerts that touch the same purchase chain or vendor set, to form cases."""
    groups: list[tuple[set, list[Alert]]] = []
    for alert in alerts:
        keys = set()
        for record_id in alert.record_ids:
            keys |= records.linked(record_id)
        overlapping = [g for g in groups if g[0] & keys]
        for group in overlapping:
            groups.remove(group)
            keys |= group[0]
        groups.append((keys, [alert, *(a for g in overlapping for a in g[1])]))
    return [members for _, members in groups]
