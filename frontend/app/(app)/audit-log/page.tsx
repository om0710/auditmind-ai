"use client";

import { useCallback, useEffect, useState } from "react";
import { ErrorNote, Loading } from "@/components/states";
import { api } from "@/services/api";
import type { AuditEntry, ChainStatus, Page } from "@/types/api";

export default function AuditLogPage() {
  const [entries, setEntries] = useState<AuditEntry[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [chain, setChain] = useState<ChainStatus | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async (cursor?: number) => {
    try {
      const page = await api<Page<AuditEntry, number>>(`/api/audit-logs${cursor ? `?cursor=${cursor}` : ""}`);
      setEntries((current) => (cursor && current ? [...current, ...page.items] : page.items));
      setNext(page.next_cursor ?? null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function verify() {
    setError("");
    try {
      setChain(await api<ChainStatus>("/api/audit-logs/verify"));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="max-w-5xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-3xl font-medium tracking-tight">History</h1>
        <button className="button-quiet" onClick={verify}>Check nobody changed it</button>
      </div>
      <ErrorNote message={error} />
      {chain && (
        <p role="status" className="card text-sm">
          {chain.intact
            ? `All good: ${chain.checked} entries checked, none changed.`
            : `Altered: the chain breaks at entry ${chain.first_broken_seq}.`}
        </p>
      )}
      {!entries ? (!error && <Loading />) : (
        <div className="card overflow-x-auto p-0">
          <table className="w-full">
            <thead>
              <tr><th className="th">Time</th><th className="th">Action</th><th className="th">By</th><th className="th">Details</th></tr>
            </thead>
            <tbody>
              {entries.map((e) => (
                <tr key={e.seq}>
                  <td className="td whitespace-nowrap">{new Date(e.created_at).toLocaleString()}</td>
                  <td className="td font-mono text-xs">{e.action}</td>
                  <td className="td">{e.actor_email ?? "System"}</td>
                  <td className="td font-mono text-xs">
                    {Object.keys(e.details).length ? JSON.stringify(e.details) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {next && <button className="button-quiet" onClick={() => load(next)}>Load more</button>}
    </div>
  );
}
