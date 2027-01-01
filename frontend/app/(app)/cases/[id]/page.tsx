"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { EvidencePanel, type Evidence } from "@/components/evidence-panel";
import { day, money } from "@/components/format";
import { ModelNotice } from "@/components/model-notice";
import { HELPER, plain, RULE, STATUS, VERDICT } from "@/components/plain";
import { useSession } from "@/components/session";
import { ErrorNote, Loading, roleLabel } from "@/components/states";
import { ReviewPanel } from "@/components/review-panel";
import { linkClass, Severity, Tabs } from "@/components/ui";
import { api, follow } from "@/services/api";
import type { AgentRun, CaseDetail, Moment } from "@/types/api";

type Finding = {
  id: string; title: string; rationale: string; severity: string; verdict: string; strength: string;
  reasons: string[]; alternatives: string[]; evidence: Evidence[]; missing: { what: string; searched: string[] }[];
};
type Calculation = { id: string; name: string; formula: string; inputs: Record<string, string>; result: string };
type Report = { narrative: string[] | null; next_steps: string[]; disclaimer: string };

const PROOF: Record<string, string> = {
  verified: "Record", supporting: "Supports the problem", contradicting: "Explains it",
  missing: "Missing", unverified_claim: "Claim, not checked",
};
const WHEN: Record<string, string> = {
  ordered: "Ordered", approved: "Boss said yes", received: "Goods arrived",
  invoiced: "Bill sent", claimed: "Claimed", paid: "Money paid",
};

// Later rounds replace earlier ones.
const data = <T,>(runs: AgentRun[], agent: string) =>
  [...runs].reverse().find((r) => r.agent === agent)?.result.data as T | undefined;

export default function CasePage() {
  const { id } = useParams<{ id: string }>();
  const { me } = useSession();
  const [detail, setDetail] = useState<CaseDetail | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState("");
  const [tab, setTab] = useState<"findings" | "summary" | "timeline" | "activity">("findings");
  const [open, setOpen] = useState<Evidence | null>(null);
  const [moments, setMoments] = useState<Moment[] | null>(null);
  const url = `/api/cases/${encodeURIComponent(id)}`;

  const load = useCallback(() => api<CaseDetail>(url).then(setDetail).catch((e) => setError(e.message)), [url]);
  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (tab === "timeline") api<Moment[]>(`${url}/timeline`).then(setMoments).catch((e) => setError(e.message));
  }, [tab, url, detail]);

  // While a worker has the case, show its progress and reload when it pauses.
  const live = detail?.investigation;
  const running = live?.status === "queued" || live?.status === "running" ? live.id : null;
  useEffect(() => {
    if (!running) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    follow(`/api/investigations/${running}/events`, (type, event) => {
      if (!stopped && type === "agent.started") setProgress(`${HELPER[String(event.agent)]?.[0] ?? "A helper"} is working…`);
    })
      .catch(() => {})
      .finally(() => {
        if (!stopped) timer = setTimeout(load, 1000); // also retries a dropped stream
      });
    return () => {
      stopped = true;
      clearTimeout(timer);
      setProgress("");
    };
  }, [running, detail, load]);

  async function investigate() {
    setBusy(true);
    setError("");
    try {
      await api(`${url}/investigate`, { method: "POST" });
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!detail) return error ? <ErrorNote message={error} /> : <Loading />;
  const { case: item, alerts, runs, approvals } = detail;
  const closed = item.status === "approved" || item.status === "rejected";
  const waiting = detail.investigation?.status === "awaiting_review";
  const findings = data<{ findings: Finding[] }>(runs, "investigation_verification")?.findings ?? [];
  const calculations = data<{ calculations: Calculation[] }>(runs, "financial_analysis")?.calculations ?? [];
  const report = data<Report>(runs, "report_generation");
  const step = closed ? 4 : waiting ? 3 : running || runs.length ? 2 : 1;
  const mayRun = me?.permissions.includes("investigations:run") && !closed && !waiting && !running;

  return (
    <div className="max-w-5xl space-y-4">
      {open && <EvidencePanel evidence={open} onClose={() => setOpen(null)} />}
      <Link className={`${linkClass} text-sm`} href="/cases">← All problems</Link>
      <div className="space-y-2">
        <p className="flex flex-wrap items-center gap-2 text-sm text-muted">
          <Severity level={item.severity} />
          <span>{item.number}</span>
          <span aria-hidden>·</span>
          <span>{STATUS[item.status] ?? item.status}</span>
        </p>
        <h1 className="text-3xl font-medium tracking-tight text-balance">{plain(item.title)}</h1>
      </div>

      <ol className="grid grid-cols-3 gap-2" aria-label="Progress">
        {["Problem found", "Proof collected", "Your answer"].map((label, n) => (
          <li key={label} aria-current={step === n + 1 ? "step" : undefined}
            className={`rounded-2xl px-4 py-3 text-sm font-medium ${step > n + 1 || (n === 0) ? "bg-lime" : step === n + 1 ? "bg-lilac" : "bg-panel text-muted"}`}>
            {step > n + 1 || n === 0 ? "✓" : n + 1} {label}
          </li>
        ))}
      </ol>

      <section className="space-y-3" aria-label="What looks wrong">
        {alerts.map((a) => (
          <div key={a.id} className="card">
            <h2 className="text-lg font-medium">{RULE[a.rule_id] ?? plain(a.title)}</h2>
            <p className="text-sm text-muted">{plain(a.title)}</p>
            <dl className="mt-3 grid gap-3 sm:grid-cols-2">
              <div className="rounded-2xl bg-white p-4">
                <dt className="text-sm text-muted">What happened</dt>
                <dd className="text-xl font-medium">{plain(a.observed)}</dd>
              </div>
              <div className="rounded-2xl bg-lime p-4">
                <dt className="text-sm text-muted">What should happen</dt>
                <dd className="text-xl font-medium">{plain(a.expected)}</dd>
              </div>
            </dl>
          </div>
        ))}
      </section>

      {item.exposure !== null && (
        <div className="card-dark flex flex-wrap gap-x-12 gap-y-4">
          <p><span className="block text-white/60">Already paid, now in question</span><span className="text-4xl font-medium tabular-nums">{money(item.exposure)}</span></p>
          <p><span className="block text-white/60">Also in question, not paid</span><span className="text-4xl font-medium tabular-nums">{money(item.at_risk ?? 0)}</span></p>
        </div>
      )}

      {!detail.model_enabled && <ModelNotice />}
      <ErrorNote message={error} />
      {mayRun && (
        <div className="card flex flex-wrap items-center justify-between gap-3">
          <p className="text-lg">{runs.length ? "Want the helpers to look again?" : "Next: let the helpers collect the proof."}</p>
          <button className={runs.length ? "button-quiet" : "button"} onClick={investigate} disabled={busy}>
            {runs.length ? "Check again" : "Check this problem →"}
          </button>
        </div>
      )}
      {running && <p role="status" className="card animate-pulse text-lg">{progress || "Starting the helpers…"}</p>}
      <ReviewPanel approvals={approvals} version={item.version} onDone={load} />

      {!!runs.length && (
        <Tabs label="Case sections" current={tab} onChange={setTab}
          tabs={[["findings", "Proof"], ["summary", "Money and summary"], ["timeline", "What happened when"], ["activity", "Who checked"]]}>
          {tab === "findings" && findings.map((f) => (
            <section key={f.id} className="card space-y-3" aria-label={f.title}>
              <h2 className="text-lg font-medium">{plain(f.title)}</h2>
              <p><span className="rounded-full bg-white px-3 py-1 text-sm font-medium">{VERDICT[f.verdict] ?? f.verdict}</span></p>
              <p>{plain(f.rationale)}</p>
              {!!f.reasons.length && <p className="text-sm text-muted">{plain(f.reasons.join(" "))}</p>}
              {!!f.alternatives.length && <p className="text-sm">It could also be: {f.alternatives.join("; ")}</p>}
              <ul className="space-y-2">
                {f.evidence.map((e, n) => (
                  <li key={n}>
                    <button onClick={() => setOpen(e)} className="flex w-full flex-wrap items-center justify-between gap-2 rounded-2xl bg-white px-4 py-3 text-left hover:bg-indigo-50">
                      <span>
                        <span className="block text-xs text-muted">{PROOF[e.relation] ?? e.relation}</span>
                        <span className="font-medium">{plain(e.label)}</span>
                        {e.quote && <q className="block text-sm text-muted">{e.quote}</q>}
                      </span>
                      <span className="text-sm text-indigo-600">See it →</span>
                    </button>
                  </li>
                ))}
                {f.missing.map((m) => (
                  <li key={m.what} className="rounded-2xl bg-rose-100 px-4 py-3">
                    <span className="block text-xs">Not found</span>
                    {plain(m.what)} (looked in: {m.searched.join(", ")})
                  </li>
                ))}
              </ul>
            </section>
          ))}

          {tab === "summary" && (<>
            {!!calculations.length && (
              <section className="card space-y-2" aria-labelledby="figures">
                <h2 id="figures" className="text-lg font-medium">How the money was worked out</h2>
                <ul className="space-y-2">
                  {calculations.map((c) => (
                    <li key={c.id} className="flex flex-wrap justify-between gap-2 rounded-2xl bg-white px-4 py-3">
                      <span>
                        {plain(c.name)}
                        <span className="block text-sm text-muted">{c.formula} ({Object.entries(c.inputs).map(([k, v]) => `${k} ${v}`).join(", ")})</span>
                      </span>
                      <span className="text-lg font-medium tabular-nums">{money(c.result)}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {report && (
              <section className="card space-y-2" aria-labelledby="report">
                <h2 id="report" className="text-lg font-medium">What you can do to be sure</h2>
                {report.narrative?.map((p, n) => <p key={n}>{p}</p>)}
                <ul className="list-disc pl-5">{report.next_steps.map((s) => <li key={s}>{plain(s)}</li>)}</ul>
                <p className="text-sm text-muted">{report.disclaimer}</p>
              </section>
            )}
          </>)}

          {tab === "timeline" && (
            <section className="card" aria-label="What happened when">
              {!moments && <Loading />}
              {moments && !moments.length && <p>No dates on record.</p>}
              <ol className="space-y-2">
                {moments?.map((m, n) => (
                  <li key={n} className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-2xl bg-white px-4 py-3">
                    <span className="w-28 text-sm text-muted">{day(m.on)}</span>
                    <span className="w-32 font-medium">{WHEN[m.kind] ?? roleLabel(m.kind)}</span>
                    <span className="min-w-0 flex-1">{plain(m.label)}</span>
                    <span className="tabular-nums">{m.amount !== null && m.amount !== undefined && money(m.amount)}</span>
                  </li>
                ))}
              </ol>
            </section>
          )}

          {tab === "activity" && (
            <ol className="grid gap-3 sm:grid-cols-2">
              {runs.map((r) => (
                <li key={r.id} className="card">
                  <p className="text-lg font-medium">{HELPER[r.agent]?.[0] ?? roleLabel(r.agent)}{r.round > 1 && ` (round ${r.round})`}</p>
                  <p className="text-sm text-muted">{HELPER[r.agent]?.[1]}</p>
                  <p className="mt-2 text-sm">{r.summary}</p>
                  <p className="mt-2 text-xs text-muted">{r.status} · {r.tool_calls.length} tool call(s) · {r.duration_ms} ms{r.model ? ` · ${r.model}` : ""}</p>
                </li>
              ))}
            </ol>
          )}
        </Tabs>
      )}
    </div>
  );
}
