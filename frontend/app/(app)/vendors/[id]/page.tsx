"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { money } from "@/components/format";
import { useSession } from "@/components/session";
import { RecordTabs } from "@/components/record-tabs";
import { ErrorNote, Loading, roleLabel } from "@/components/states";
import { linkClass, Severity } from "@/components/ui";
import { api } from "@/services/api";
import type { CaseSummary, VendorDetail } from "@/types/api";

export default function VendorPage() {
  const { id } = useParams<{ id: string }>();
  const [vendor, setVendor] = useState<VendorDetail | null>(null);
  const [error, setError] = useState("");

  const { me } = useSession();
  const [cases, setCases] = useState<CaseSummary[] | null>(null);
  const [saveError, setSaveError] = useState("");
  const [saved, setSaved] = useState("");
  const url = `/api/vendors/${encodeURIComponent(id)}`;
  const load = useCallback(() => api<VendorDetail>(url).then(setVendor).catch((e) => setError(e.message)), [url]);

  useEffect(() => {
    load();
    api<CaseSummary[]>(`${url}/cases`).then(setCases).catch((e) => setError(e.message));
  }, [load, url]);

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    setSaveError("");
    setSaved("");
    try {
      // An emptied optional field is cleared; the name is required by the form.
      await api(url, { method: "PATCH", body: Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v || null])) });
      await load();
      setSaved("Saved.");
    } catch (e) {
      setSaveError((e as Error).message);
    }
  }

  if (error) return <ErrorNote message={error} />;
  if (!vendor) return <Loading />;

  const facts = [
    ["Category", vendor.category ?? "—"],
    ["Email", vendor.email ?? "—"],
    ["Address", vendor.address ?? "—"],
    ["Tax ID", vendor.tax_id_last4 ? `•••• ${vendor.tax_id_last4}` : "—"],
    ["Bank account", vendor.bank_accounts.map((a) => `•••• ${a.account_last4}`).join(", ") || "—"],
    ["Purchase orders", vendor.purchase_order_count],
    ["Invoices", `${vendor.invoice_count} (${money(vendor.invoiced_total)})`],
    ["Total paid", money(vendor.paid_total)],
  ];

  return (
    <div className="max-w-5xl space-y-4">
      <Link className="text-sm text-indigo-600 underline dark:text-indigo-400" href="/vendors">All vendors</Link>
      <h1 className="text-xl font-semibold">{vendor.name} <span className="text-sm font-normal text-neutral-600 dark:text-neutral-400">{vendor.code}</span></h1>
      <p className="text-sm"><Link className={linkClass} href={`/graph?vendor=${vendor.id}`}>Show connections in the knowledge graph</Link></p>
      <dl className="card grid gap-3 text-sm sm:grid-cols-2">
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-neutral-600 dark:text-neutral-400">{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {me?.permissions.includes("records:write") && (
        <details className="card">
          <summary className="cursor-pointer text-sm font-medium">Edit vendor</summary>
          <form onSubmit={save} className="mt-3 grid gap-3 sm:grid-cols-2">
            <label><span className="label">Name</span><input className="input" name="name" required maxLength={200} defaultValue={vendor.name} /></label>
            <label><span className="label">Category</span><input className="input" name="category" maxLength={100} defaultValue={vendor.category ?? ""} /></label>
            <label><span className="label">Email</span><input className="input" name="email" type="email" defaultValue={vendor.email ?? ""} /></label>
            <label><span className="label">Address</span><input className="input" name="address" maxLength={400} defaultValue={vendor.address ?? ""} /></label>
            <label>
              <span className="label">Status</span>
              <select className="input" name="status" defaultValue={vendor.status}>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>
            </label>
            <div className="space-y-2 sm:col-span-2">
              <ErrorNote message={saveError} />
              <button className="button">Save changes</button>
              <span role="status" className="ml-3 text-sm">{saved}</span>
            </div>
          </form>
        </details>
      )}
      <section className="card space-y-2" aria-labelledby="cases">
        <h2 id="cases" className="text-sm font-semibold">Cases involving this vendor</h2>
        {!cases && <Loading />}
        {cases && !cases.length && <p className="text-sm text-neutral-600 dark:text-neutral-400">None.</p>}
        <ul className="space-y-1 text-sm">
          {cases?.map((c) => (
            <li key={c.id} className="flex flex-wrap gap-x-3">
              <Link className={linkClass} href={`/cases/${c.id}`}>{c.number}</Link>
              <Severity level={c.severity} />
              <span>{roleLabel(c.status)}</span>
              <span className="text-neutral-600 dark:text-neutral-400">{c.title}</span>
            </li>
          ))}
        </ul>
      </section>
      <RecordTabs vendorId={vendor.id} />
    </div>
  );
}
