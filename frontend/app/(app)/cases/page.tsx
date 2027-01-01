"use client";

import { useCallback, useEffect, useState } from "react";
import { CaseCard } from "@/components/case-card";
import { ModelNotice } from "@/components/model-notice";
import { useSession } from "@/components/session";
import { ErrorNote, Loading } from "@/components/states";
import { PageHeader } from "@/components/ui";
import { api } from "@/services/api";
import type { Case, CaseList, MonitoringResult } from "@/types/api";

const DONE = ["approved", "rejected"];
const GROUPS: [string, string, (c: Case) => boolean][] = [
  ["todo", "To check", (c) => !DONE.includes(c.status) && c.status !== "awaiting_review"],
  ["waiting", "Waiting for you", (c) => c.status === "awaiting_review"],
  ["done", "Done", (c) => DONE.includes(c.status)],
  ["all", "Everything", () => true],
];

export default function CasesPage() {
  const { me } = useSession();
  const [list, setList] = useState<CaseList | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [group, setGroup] = useState("todo");
  const [search, setSearch] = useState("");

  const load = useCallback(() => api<CaseList>("/api/cases").then(setList).catch((e) => setError(e.message)), []);
  useEffect(() => {
    load();
  }, [load]);

  async function check() {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await api<MonitoringResult>("/api/monitoring/run", { method: "POST" });
      setMessage(result.cases_opened || result.new_alerts
        ? `Found ${result.cases_opened} new problem(s). ${result.errors.join(" ")}`
        : `Checked everything. Nothing new. ${result.errors.join(" ")}`);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const matches = GROUPS.find(([key]) => key === group)![2];
  const shown = (list?.items ?? []).filter((c) =>
    matches(c) && `${c.number} ${c.title}`.toLowerCase().includes(search.trim().toLowerCase()));

  return (
    <div className="max-w-5xl space-y-4">
      <PageHeader title="Problems"
        action={me?.permissions.includes("investigations:run") && (
          <button className="button" onClick={check} disabled={busy}>{busy ? "Looking…" : "Look for new problems"}</button>
        )}>
        Each one is something that looks odd. Open it to see why.
      </PageHeader>
      {message && <p role="status" className="rounded-2xl bg-lime px-4 py-3">{message}</p>}
      <ErrorNote message={error} />
      {!list ? (
        <Loading />
      ) : (
        <>
          {!list.model_enabled && <ModelNotice />}
          <div className="flex flex-wrap items-center gap-2">
            {GROUPS.map(([key, label, test]) => (
              <button key={key} onClick={() => setGroup(key)} aria-pressed={group === key}
                className="button-quiet aria-pressed:bg-ink aria-pressed:text-white">
                {label} ({list.items.filter(test).length})
              </button>
            ))}
            <input className="input ml-auto max-w-xs" type="search" aria-label="Search problems" placeholder="Search…"
              value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          {!shown.length && <p className="card">Nothing here.</p>}
          {shown.map((c) => <CaseCard key={c.id} item={c} />)}
        </>
      )}
    </div>
  );
}
