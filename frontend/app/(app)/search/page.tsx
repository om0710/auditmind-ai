"use client";

import Link from "next/link";
import { useState } from "react";
import { PageHeader } from "@/components/ui";
import { ErrorNote, roleLabel } from "@/components/states";
import { api } from "@/services/api";
import type { SearchHit } from "@/types/api";

const KINDS = ["policy", "contract", "invoice", "purchase_order", "payment_register", "vendor_master", "other"];

export default function SearchPage() {
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      setHits(await api<SearchHit[]>("/api/search", {
        method: "POST",
        body: { query: form.get("query"), kind: form.get("kind") || null },
      }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="max-w-4xl space-y-4">
      <PageHeader title="Search files">Type a question. You get the closest lines from the files, not a final answer.</PageHeader>
      <form onSubmit={run} className="flex flex-wrap items-end gap-3">
        <label className="min-w-64 flex-1">
          <span className="label">Question or words</span>
          <input className="input" type="search" name="query" required minLength={2} maxLength={300} />
        </label>
        <label>
          <span className="label">In</span>
          <select className="input" name="kind">
            <option value="">All documents</option>
            {KINDS.map((k) => <option key={k} value={k}>{roleLabel(k)}</option>)}
          </select>
        </label>
        <button className="button" disabled={busy}>{busy ? "Searching…" : "Search"}</button>
      </form>
      <p className="text-sm text-neutral-600 dark:text-neutral-400">
        Results are the closest passages, ranked. They are not answers, and a top result can be wrong.
      </p>
      <ErrorNote message={error} />
      {hits && !hits.length && <p className="card text-sm">No passages found.</p>}
      <ol className="space-y-3" aria-live="polite">
        {hits?.map((hit) => (
          <li key={hit.chunk_id} className="card space-y-1">
            <Link className="break-all text-sm font-medium text-indigo-600 underline dark:text-indigo-400"
              href={`/documents/${hit.document_id}?chunk=${hit.chunk_id}`}>
              {hit.filename} · {hit.locator}
            </Link>
            <p className="text-xs text-neutral-600 dark:text-neutral-400">{roleLabel(hit.kind)}</p>
            {hit.suspicious && (
              <p className="text-xs text-amber-700 dark:text-amber-400">
                This document contains text that reads like instructions to an AI.
              </p>
            )}
            <p className="whitespace-pre-wrap break-words text-sm">{hit.text}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}
