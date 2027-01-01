import type { Column } from "@/components/data-table";
import { day, money } from "@/components/format";
import type { Invoice, Payment, PurchaseOrder, Transaction } from "@/types/api";

export const orderColumns: Column<PurchaseOrder>[] = [
  { label: "Order", cell: (r) => r.number },
  { label: "Date", cell: (r) => day(r.ordered_on) },
  { label: "Tax", cell: (r) => money(r.tax_amount), numeric: true },
  { label: "Total", cell: (r) => money(r.total), numeric: true },
];
export const invoiceColumns: Column<Invoice>[] = [
  { label: "Invoice", cell: (r) => r.number },
  { label: "Date", cell: (r) => day(r.issued_on) },
  { label: "Purchase order", cell: (r) => (r.purchase_order_id ? "Linked" : "None") },
  { label: "Total", cell: (r) => money(r.total), numeric: true },
];
export const paymentColumns: Column<Payment>[] = [
  { label: "Reference", cell: (r) => r.reference },
  { label: "Paid on", cell: (r) => day(r.paid_on) },
  { label: "Account", cell: (r) => (r.account_last4 ? `•••• ${r.account_last4}` : "—") },
  { label: "Amount", cell: (r) => money(r.amount), numeric: true },
];
export const transactionColumns: Column<Transaction>[] = [
  { label: "Reference", cell: (r) => r.reference },
  { label: "Date", cell: (r) => day(r.occurred_on) },
  { label: "Type", cell: (r) => r.kind[0].toUpperCase() + r.kind.slice(1) },
  { label: "Amount", cell: (r) => money(r.amount), numeric: true },
];
