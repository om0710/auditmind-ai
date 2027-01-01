"use client";

import Link from "next/link";
import { useRef } from "react";
import { roleLabel } from "@/components/states";

export const linkClass = "text-indigo-600 underline underline-offset-2";

// Colour supports the words; the words are always there.
const SEVERITY: Record<string, [string, string]> = {
  critical: ["Very urgent", "bg-red-200 text-red-900"],
  high: ["Urgent", "bg-rose-200 text-rose-900"],
  medium: ["Check soon", "bg-amber-200 text-amber-900"],
  low: ["Small", "bg-white text-ink"],
};

export function Severity({ level }: { level: string }) {
  const [words, tone] = SEVERITY[level] ?? [roleLabel(level), "bg-white text-ink"];
  return <span className={`inline-block whitespace-nowrap rounded-full px-3 py-0.5 text-sm font-medium ${tone}`}>{words}</span>;
}

export function PageHeader({ title, children, action }: { title: React.ReactNode; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-4">
      <div className="space-y-1">
        <h1 className="text-3xl font-medium tracking-tight text-balance">{title}</h1>
        {children && <p className="max-w-2xl text-base text-muted">{children}</p>}
      </div>
      {action}
    </header>
  );
}

export function StatTile({ label, value, note, href, tag }: { label: string; value: React.ReactNode; note?: string; href?: string; tag?: string }) {
  const body = (
    <>
      <p className="text-base">{label}</p>
      <p className="mt-6 flex flex-wrap items-end justify-between gap-2">
        <span className="text-4xl font-medium tracking-tight tabular-nums">{value}</span>
        {tag && <span className="rounded-full bg-lime px-3 py-1 text-sm">{tag}</span>}
      </p>
      {note && <p className="mt-2 text-sm text-muted">{note}</p>}
    </>
  );
  return href ? <Link href={href} className="card block hover:bg-[#d9ddd8]">{body}</Link> : <div className="card">{body}</div>;
}

// Horizontal bars for comparing one measure. Every value is also written out.
export function BarList({ title, rows, format, empty = "No data yet." }: {
  title: string;
  rows: { label: string; value: number; href?: string }[];
  format?: (value: number) => string;
  empty?: string;
}) {
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <section className="card space-y-3" aria-label={title}>
      <h2 className="text-lg font-medium">{title}</h2>
      {!rows.length && <p className="text-sm text-neutral-600 dark:text-neutral-400">{empty}</p>}
      <ul className="space-y-2">
        {rows.map((r) => (
          <li key={r.label} className="grid grid-cols-[minmax(0,3fr)_minmax(0,2fr)_auto] items-center gap-3 text-sm">
            <span title={r.label}>
              {r.href ? <Link className={linkClass} href={r.href}>{r.label}</Link> : r.label}
            </span>
            <span aria-hidden className="h-3 rounded-full bg-white">
              <span className="block h-3 rounded-full bg-lilac" style={{ width: `${(100 * r.value) / max}%` }} />
            </span>
            <span className="text-right tabular-nums">{format ? format(r.value) : r.value}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// Tabs that work with the keyboard: arrows move, only the current tab is in the tab order.
export function Tabs<K extends string>({ label, tabs, current, onChange, children }: {
  label: string;
  tabs: [K, string][];
  current: K;
  onChange: (key: K) => void;
  children: React.ReactNode;
}) {
  const list = useRef<HTMLDivElement>(null);
  function move(event: React.KeyboardEvent) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = (tabs.findIndex(([k]) => k === current) + step + tabs.length) % tabs.length;
    onChange(tabs[next][0]);
    list.current?.querySelectorAll("button")[next].focus();
  }
  return (
    <div className="space-y-3">
      <div ref={list} role="tablist" aria-label={label} className="flex flex-wrap gap-1" onKeyDown={move}>
        {tabs.map(([key, text]) => (
          <button key={key} id={`tab-${key}`} role="tab" aria-selected={key === current} aria-controls="tabpanel"
            tabIndex={key === current ? 0 : -1} onClick={() => onChange(key)}
            className="button-quiet aria-selected:bg-ink aria-selected:text-white">
            {text}
          </button>
        ))}
      </div>
      <div id="tabpanel" role="tabpanel" aria-labelledby={`tab-${current}`} className="space-y-4">{children}</div>
    </div>
  );
}
