"use client";

import { useCallback, useEffect, useState } from "react";
import { ErrorNote, Loading } from "@/components/states";
import { api } from "@/services/api";
import type { Page } from "@/types/api";

export type Column<T> = { label: string; cell: (row: T) => React.ReactNode; numeric?: boolean };

// A cursor-paged table over one list endpoint. Change `reloadKey` to fetch again.
export function DataTable<T extends { id: string }>({ url, columns, reloadKey = 0, empty }: {
  url: string;
  columns: Column<T>[];
  reloadKey?: number;
  empty: string;
}) {
  const [state, setState] = useState<{ url: string; rows: T[]; next?: string | null } | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async (cursor?: string, signal?: { stale: boolean }) => {
    setError("");
    try {
      const separator = url.includes("?") ? "&" : "?";
      const page = await api<Page<T>>(cursor ? `${url}${separator}cursor=${encodeURIComponent(cursor)}` : url);
      if (signal?.stale) return; // a newer search replaced this one
      setState((current) => ({
        url,
        rows: cursor && current ? [...current.rows, ...page.items] : page.items,
        next: page.next_cursor,
      }));
    } catch (e) {
      if (!signal?.stale) setError((e as Error).message);
    }
  }, [url]);

  useEffect(() => {
    const signal = { stale: false };
    load(undefined, signal);
    return () => {
      signal.stale = true;
    };
  }, [load, reloadKey]);

  if (error) return <ErrorNote message={error} />;
  if (!state || state.url !== url) return <Loading />;
  if (!state.rows.length) return <p className="card text-sm text-neutral-600 dark:text-neutral-400">{empty}</p>;
  return (
    <div className="space-y-3">
      <div className="card overflow-x-auto p-0" tabIndex={0} role="region" aria-label="Table">
        <table className="w-full">
          <thead>
            <tr>{columns.map((c) => <th key={c.label} scope="col" className={`th ${c.numeric ? "text-right" : ""}`}>{c.label}</th>)}</tr>
          </thead>
          <tbody>
            {state.rows.map((row) => (
              <tr key={row.id}>
                {columns.map((c) => (
                  <td key={c.label} className={`td ${c.numeric ? "text-right tabular-nums" : ""}`}>{c.cell(row)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {state.next && <button className="button-quiet" onClick={() => load(state.next!)}>Load more</button>}
    </div>
  );
}
