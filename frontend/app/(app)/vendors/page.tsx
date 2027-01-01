"use client";

import Link from "next/link";
import { useState } from "react";
import { DataTable } from "@/components/data-table";
import { useSession } from "@/components/session";
import { PageHeader } from "@/components/ui";
import { ErrorNote } from "@/components/states";
import { api } from "@/services/api";
import type { Vendor } from "@/types/api";

export default function VendorsPage() {
  const { me } = useSession();
  const [search, setSearch] = useState("");
  const [version, setVersion] = useState(0);
  const [error, setError] = useState("");

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const body = Object.fromEntries([...new FormData(form)].filter(([, value]) => value !== ""));
    setError("");
    try {
      await api("/api/vendors", { method: "POST", body });
      form.reset();
      setVersion((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="max-w-5xl space-y-4">
      <PageHeader title="Sellers">The companies that sell things to us. Open one to see its bills and problems.</PageHeader>
      {me?.permissions.includes("records:write") && (
        <details className="card">
          <summary className="cursor-pointer text-sm font-medium">Add a vendor</summary>
          <form onSubmit={create} className="mt-3 grid gap-3 sm:grid-cols-2">
            <label><span className="label">Code</span><input className="input" name="code" required maxLength={30} /></label>
            <label><span className="label">Name</span><input className="input" name="name" required maxLength={200} /></label>
            <label><span className="label">Category</span><input className="input" name="category" maxLength={100} /></label>
            <label><span className="label">Email</span><input className="input" name="email" type="email" /></label>
            <label><span className="label">Tax ID</span><input className="input" name="tax_id" minLength={4} maxLength={30} autoComplete="off" /></label>
            <label><span className="label">Bank account</span><input className="input" name="bank_account" minLength={6} maxLength={34} autoComplete="off" /></label>
            <div className="sm:col-span-2 space-y-2">
              <ErrorNote message={error} />
              <button className="button">Add vendor</button>
            </div>
          </form>
        </details>
      )}
      <label className="block max-w-xs">
        <span className="label">Search by name</span>
        <input className="input" type="search" value={search} onChange={(e) => setSearch(e.target.value)} maxLength={100} />
      </label>
      <DataTable<Vendor>
        url={`/api/vendors${search ? `?q=${encodeURIComponent(search)}` : ""}`}
        reloadKey={version}
        empty="No vendors match."
        columns={[
          { label: "Code", cell: (v) => v.code },
          { label: "Name", cell: (v) => <Link className="text-indigo-600 underline dark:text-indigo-400" href={`/vendors/${v.id}`}>{v.name}</Link> },
          { label: "Category", cell: (v) => v.category ?? "—" },
          { label: "Status", cell: (v) => (v.status === "active" ? "Active" : "Inactive") },
        ]}
      />
    </div>
  );
}
