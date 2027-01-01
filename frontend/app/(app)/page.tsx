"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CaseCard } from "@/components/case-card";
import { money } from "@/components/format";
import { HELPER, RULE } from "@/components/plain";
import { useSession } from "@/components/session";
import { ErrorNote, Loading } from "@/components/states";
import { BarList, PageHeader, StatTile } from "@/components/ui";
import { api } from "@/services/api";
import type { Case, CaseList, Readiness, Risk, Totals } from "@/types/api";

const month = (key: string) => new Date(`${key}-01`).toLocaleDateString("en-IN", { month: "short" });
const short = (value: number) =>
  new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", notation: "compact", maximumFractionDigits: 1 }).format(value);
const RANK: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };

const STEPS = [
  ["1", "We spot a problem", "13 simple checks look at every bill and payment."],
  ["2", "Helpers collect proof", "They find the records and work out the money."],
  ["3", "You decide", "Nothing is closed until a person answers."],
];

export default function HomePage() {
  const { me } = useSession();
  const [risk, setRisk] = useState<Risk | null>(null);
  const [cases, setCases] = useState<Case[] | null>(null);
  const [totals, setTotals] = useState<Totals | null>(null);
  const [health, setHealth] = useState<Readiness | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [error, setError] = useState("");
  const canRead = me?.permissions.includes("records:read");

  useEffect(() => {
    if (!canRead) return;
    const fail = (e: Error) => setError(e.message);
    api<Risk>("/api/dashboard/risk").then(setRisk).catch(fail);
    api<CaseList>("/api/cases").then((l) => setCases(l.items)).catch(fail);
    api<Totals>("/api/dashboard/overview").then(setTotals).catch(fail);
  }, [canRead]);

  useEffect(() => {
    // A 503 still carries the per-service detail, so read the body either way.
    fetch("/health/ready").then((r) => r.json()).then(setHealth).catch(() => setError("Could not reach the API."));
  }, []);

  // The most useful next step: something waiting for an answer, else the most urgent unchecked one.
  const urgent = [...(cases ?? [])].sort((a, b) => RANK[a.severity] - RANK[b.severity] || a.number.localeCompare(b.number));
  const next = urgent.find((c) => c.status === "awaiting_review") ?? urgent.find((c) => c.status === "open");

  const paid = risk?.paid_by_month.map((r) => ({ key: r.label, value: Number(r.amount), count: r.count })) ?? [];
  const top = Math.max(...paid.map((p) => p.value), 1);
  // Start on the biggest month; a month with one small payment looks like an empty chart.
  const shown = paid[picked ?? paid.findIndex((p) => p.value === top)];

  return (
    <div className="max-w-6xl space-y-5">
      <PageHeader title="Hello! Here is what needs a look"
        action={<Link href="/cases" className="button">See all problems →</Link>}>
        These are things to check. A problem on this list does not mean anyone did something wrong.
      </PageHeader>
      <ErrorNote message={error} />
      {canRead && !risk && !error && <Loading />}

      {next && (
        <section aria-labelledby="next" className="space-y-2">
          <h2 id="next" className="text-lg font-medium">Start here</h2>
          <CaseCard item={next} action={me?.read_only ? "Look" : next.status === "awaiting_review" ? "Give your answer" : "Check this"} />
        </section>
      )}

      {risk && (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <StatTile label="Problems to check" value={risk.open_cases} href="/cases" />
            <StatTile label="Waiting for your answer" value={risk.pending_approvals}
              href={me?.permissions.includes("approvals:decide") ? "/approvals" : undefined} />
            <StatTile label="Money in question" value={risk.exposure === null ? "—" : short(Number(risk.exposure))}
              note={risk.exposure === null ? "Check a problem to see this" : `${money(risk.exposure)}, already paid, in ${risk.investigated} checked problem(s)`} />
          </div>

          {shown && (
            <section className="card-dark" aria-labelledby="paid">
              <h2 id="paid" className="text-white/70">Money paid out in {month(shown.key)} {shown.key.slice(0, 4)}</h2>
              <p className="text-4xl font-medium tabular-nums">{money(shown.value)}</p>
              <p className="text-sm text-white/60">{shown.count} {shown.count === 1 ? "payment" : "payments"}. Tap a bar to see another month.</p>
              <div className="mt-6 flex h-56 items-end gap-2">
                {paid.map((p, n) => (
                  <button key={p.key} onClick={() => setPicked(n)} aria-pressed={p === shown}
                    aria-label={`${month(p.key)} ${p.key.slice(0, 4)}: ${money(p.value)}`}
                    className="group flex h-full min-w-0 flex-1 flex-col justify-end gap-2">
                    <span className={`block w-full rounded-xl ${p === shown ? "bg-lime" : "bg-white/10 group-hover:bg-white/20"}`}
                      style={{ height: `${Math.max((88 * p.value) / top, 3)}%` }} />
                    <span className="truncate text-xs text-white/70">{month(p.key)}</span>
                  </button>
                ))}
              </div>
            </section>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            <BarList title="What kind of problems" empty="No problems found yet."
              rows={risk.by_rule.map((r) => ({ label: RULE[r.label] ?? r.label, value: r.count }))} />
            <BarList title="Sellers with the most problems" empty="No open problems."
              rows={risk.by_vendor.map((r) => ({ label: r.label, value: r.count, href: `/vendors/${r.id}` }))} />
          </div>
        </>
      )}

      <section aria-labelledby="how" className="space-y-2">
        <h2 id="how" className="text-lg font-medium">How it works</h2>
        <ol className="grid gap-4 sm:grid-cols-3">
          {STEPS.map(([n, title, text]) => (
            <li key={n} className="card">
              <span className="grid size-10 place-items-center rounded-full bg-lilac text-lg font-semibold">{n}</span>
              <p className="mt-3 text-lg font-medium">{title}</p>
              <p className="text-sm text-muted">{text}</p>
            </li>
          ))}
        </ol>
      </section>

      <details className="card">
        <summary className="cursor-pointer font-medium">Technical details</summary>
        <div className="mt-4 space-y-4 text-sm">
          {totals && (
            <p>{totals.vendors} sellers, {totals.purchase_orders} orders, {totals.invoices} bills, {totals.payments} payments, {totals.documents} files. Total paid {money(totals.paid_total)}.</p>
          )}
          {!!risk?.agents.length && (
            <ul className="space-y-1">
              {risk.agents.map((a) => (
                <li key={a.agent}>{HELPER[a.agent]?.[0] ?? a.agent}: {a.runs} runs, {a.failed} failed, {a.average_ms} ms on average, {a.tokens} AI tokens</li>
              ))}
            </ul>
          )}
          {health && <p>{Object.entries(health.checks).map(([name, state]) => `${name}: ${state.replaceAll("_", " ")}`).join(" · ")}</p>}
        </div>
      </details>
    </div>
  );
}
