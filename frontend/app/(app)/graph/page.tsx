"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { EvidencePanel, type Evidence } from "@/components/evidence-panel";
import { ErrorNote, Loading, roleLabel } from "@/components/states";
import { linkClass, PageHeader } from "@/components/ui";
import { api } from "@/services/api";
import type { GraphNode, Page, Vendor, VendorGraph } from "@/types/api";

const WIDTH = 250;
const HEIGHT = 34;
const VIEWABLE = ["Vendor", "PurchaseOrder", "Invoice", "Payment", "ExpenseClaim"];
const words = (type: string) => type.replaceAll("_", " ").toLowerCase();

function Explorer() {
  const router = useRouter();
  const vendor = useSearchParams().get("vendor") ?? "";
  const [hops, setHops] = useState(2);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [graph, setGraph] = useState<VendorGraph | null>(null);
  const [open, setOpen] = useState<Evidence | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Page<Vendor>>("/api/vendors?limit=100").then((p) => setVendors(p.items)).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (!vendor) return;
    let stale = false;
    setGraph(null);
    setError("");
    api<VendorGraph>(`/api/vendors/${encodeURIComponent(vendor)}/graph?hops=${hops}`)
      .then((g) => !stale && setGraph(g))
      .catch((e) => !stale && setError(e.message));
    return () => {
      stale = true;
    };
  }, [vendor, hops]);

  function choose(node: GraphNode) {
    if (node.kind === "Vendor" && node.id !== vendor) router.push(`/graph?vendor=${node.id}`);
    else if (VIEWABLE.includes(node.kind))
      setOpen({ kind: "record", source_id: node.id, relation: "linked", label: node.name, quote: null, document_id: null });
  }

  // Columns by distance from the chosen vendor, so lines read left to right.
  const columns: GraphNode[][] = [];
  graph?.nodes.forEach((n) => (columns[n.depth] ??= []).push(n));
  const place = new Map<string, [number, number]>();
  columns.forEach((column, x) => column.forEach((n, y) => place.set(n.id, [x * WIDTH, y * HEIGHT])));
  const names = new Map(graph?.nodes.map((n) => [n.id, n.name]));
  const size = [columns.length * WIDTH, Math.max(...columns.map((c) => c.length), 1) * HEIGHT];

  return (
    <div className="max-w-6xl space-y-4">
      {open && <EvidencePanel evidence={open} onClose={() => setOpen(null)} />}
      <PageHeader title="Who is linked">
        Pick a seller to see what it is connected to. A connection is something to check, not proof of wrongdoing.
      </PageHeader>
      <div className="flex flex-wrap items-end gap-3">
        <label className="min-w-48">
          <span className="label">Seller</span>
          <select className="input" value={vendor} onChange={(e) => router.push(e.target.value ? `/graph?vendor=${e.target.value}` : "/graph")}>
            <option value="">Choose a seller</option>
            {vendors.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select>
        </label>
        <label>
          <span className="label">Steps out</span>
          <select className="input" value={hops} onChange={(e) => setHops(Number(e.target.value))}>
            {[1, 2, 3].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
      </div>
      <ErrorNote message={error} />
      {vendor && !graph && !error && <Loading />}
      {graph && (
        <>
          <p role="status" className="text-sm text-neutral-600 dark:text-neutral-400">
            {graph.nodes.length} items, {graph.edges.length} connections.
            {graph.truncated && " Too many to show all; reduce the steps."}
          </p>
          <div className="card hidden max-h-[70vh] overflow-auto md:block" tabIndex={0} role="region" aria-label="Diagram. The same connections are listed below.">
            <svg width={size[0]} height={size[1]} className="text-sm">
              {graph.edges.map((e, i) => {
                const from = place.get(e.source);
                const to = place.get(e.target);
                if (!from || !to) return null;
                const [a, b] = from[0] <= to[0] ? [from, to] : [to, from];
                const start = a[0] === b[0] ? a[0] : a[0] + WIDTH - 40;
                return (
                  <path key={i} fill="none" className="stroke-neutral-400 dark:stroke-neutral-600"
                    d={`M ${start} ${a[1] + 13} C ${start + (a[0] === b[0] ? -14 : 20)} ${a[1] + 13}, ${b[0] - 20} ${b[1] + 13}, ${b[0]} ${b[1] + 13}`}>
                    <title>{`${names.get(e.source)} ${words(e.type)} ${names.get(e.target)}`}</title>
                  </path>
                );
              })}
              {graph.nodes.map((n) => {
                const [x, y] = place.get(n.id)!;
                const usable = VIEWABLE.includes(n.kind) && !(n.kind === "Vendor" && n.id === vendor);
                return (
                  <g key={n.id} transform={`translate(${x} ${y})`} onClick={() => usable && choose(n)} className={usable ? "cursor-pointer" : ""}>
                    <title>{`${roleLabel(n.kind)}: ${n.name}`}</title>
                    <rect width={WIDTH - 40} height={26} rx={6}
                      className={n.kind === "Vendor" ? "fill-indigo-100 stroke-indigo-500 dark:fill-indigo-950" : "fill-white stroke-neutral-300 dark:fill-neutral-900 dark:stroke-neutral-700"} />
                    <text x={8} y={17} className="fill-neutral-900 text-xs dark:fill-neutral-100">
                      {n.name.length > 30 ? `${n.name.slice(0, 29)}…` : n.name}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
          <div className="card overflow-x-auto p-0" tabIndex={0} role="region" aria-label="Connections">
            <table className="w-full">
              <thead>
                <tr>{["From", "Connection", "To"].map((h) => <th key={h} scope="col" className="th">{h}</th>)}</tr>
              </thead>
              <tbody>
                {graph.edges.map((e, i) => (
                  <tr key={i}>
                    {[e.source, null, e.target].map((id, n) => {
                      if (!id) return <td key={n} className="td">{words(e.type)}</td>;
                      const node = graph.nodes.find((x) => x.id === id)!;
                      return (
                        <td key={n} className="td">
                          {VIEWABLE.includes(node.kind) ? <button className={`${linkClass} text-left`} onClick={() => choose(node)}>{node.name}</button> : node.name}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {!vendor && <p className="card text-sm">Choose a seller, or open one from its <Link className={linkClass} href="/vendors">profile</Link>.</p>}
    </div>
  );
}

export default function GraphPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Explorer />
    </Suspense>
  );
}
