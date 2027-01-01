"use client";

import { useState } from "react";
import { RecordTabs } from "@/components/record-tabs";
import { useSession } from "@/components/session";
import { PageHeader } from "@/components/ui";
import { ErrorNote } from "@/components/states";
import { api } from "@/services/api";
import type { ImportResult } from "@/types/api";

export default function RecordsPage() {
  const { me } = useSession();
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);

  async function upload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setError("");
    setResult(null);
    try {
      setResult(await api<ImportResult>("/api/imports", { method: "POST", body: new FormData(form) }));
      form.reset();
      setVersion((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="max-w-5xl space-y-4">
      <PageHeader title="Bills and orders">Everything that was ordered, billed and paid.</PageHeader>
      {me?.permissions.includes("records:write") && (
        <details className="card">
          <summary className="cursor-pointer text-sm font-medium">Import from CSV or Excel</summary>
          <form onSubmit={upload} className="mt-3 flex flex-wrap items-end gap-3">
            <label>
              <span className="label">Record type</span>
              <select className="input" name="record_type">
                <option value="vendors">Vendors</option>
                <option value="purchase_orders">Purchase orders</option>
                <option value="invoices">Invoices</option>
                <option value="payments">Payments</option>
              </select>
            </label>
            <label><span className="label">File</span><input className="input" type="file" name="file" accept=".csv,.xlsx" required /></label>
            <button className="button" disabled={busy}>Import</button>
          </form>
          <p className="mt-2 text-xs text-neutral-600 dark:text-neutral-400">
            Columns — vendors: code, name. Orders: number, vendor_code, department, ordered_on, description, quantity, unit_price, tax_amount.
            Invoices: number, vendor_code, po_number, issued_on, subtotal, tax_amount, total. Payments: reference, vendor_code, invoice_number, paid_on, amount.
          </p>
          <div className="mt-2 space-y-2">
            <ErrorNote message={error} />
            {result && (
              <div role="status" className="text-sm">
                <p>{result.created} saved, {result.failed} rejected.</p>
                <ul className="list-disc pl-5">
                  {result.errors.map((e) => <li key={String(e.row)}>Row {String(e.row)}: {String(e.message)}</li>)}
                </ul>
              </div>
            )}
          </div>
        </details>
      )}
      <RecordTabs reloadKey={version} />
    </div>
  );
}
