"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { money } from "@/components/format";
import { ErrorNote, Loading, roleLabel } from "@/components/states";
import { linkClass } from "@/components/ui";
import { api } from "@/services/api";
import type { DocumentContent, RecordView } from "@/types/api";

export type Evidence = {
  kind: string; source_id: string; relation: string; label: string;
  quote: string | null; document_id: string | null;
};

// A native modal dialog: focus stays inside and Escape closes it.
export function EvidencePanel({ evidence, onClose }: { evidence: Evidence; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => dialog.current?.showModal(), []);

  return (
    <dialog ref={dialog} onClose={onClose} aria-labelledby="evidence-title"
      className="m-0 ml-auto h-dvh max-h-none w-full max-w-lg overflow-y-auto rounded-l-3xl bg-canvas p-6 text-ink backdrop:bg-black/50">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <p className="text-xs uppercase text-neutral-600 dark:text-neutral-400">Proof · {roleLabel(evidence.relation)}</p>
          <h2 id="evidence-title" className="font-semibold">{evidence.label}</h2>
        </div>
        <button className="button-quiet" onClick={() => dialog.current?.close()}>Close</button>
      </div>
      {evidence.document_id ? <Passage evidence={evidence} /> : <Record id={evidence.source_id} />}
    </dialog>
  );
}

export function Record({ id }: { id: string }) {
  const [record, setRecord] = useState<RecordView | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<RecordView>(`/api/record-views/${encodeURIComponent(id)}`).then(setRecord).catch((e) => setError(e.message));
  }, [id]);
  if (error) return <ErrorNote message={error} />;
  if (!record) return <Loading />;
  return (
    <div className="space-y-3 text-sm">
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        {record.facts.map((f) => (
          <div key={f.label} className="contents">
            <dt className="text-neutral-600 dark:text-neutral-400">{f.label}</dt>
            <dd className="tabular-nums">{f.money && f.value !== "—" ? money(f.value) : f.value}</dd>
          </div>
        ))}
      </dl>
      {!!record.lines.length && (
        <table className="w-full">
          <thead>
            <tr><th scope="col" className="th">Item</th><th scope="col" className="th text-right">Qty</th><th scope="col" className="th text-right">Unit price</th></tr>
          </thead>
          <tbody>
            {record.lines.map((l, n) => (
              <tr key={n}><td className="td">{l.description}</td><td className="td text-right tabular-nums">{Number(l.quantity)}</td><td className="td text-right tabular-nums">{money(l.unit_price)}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="flex flex-wrap gap-3">
        {record.vendor_id && <Link className={linkClass} href={`/vendors/${record.vendor_id}`}>Vendor profile</Link>}
        {record.vendor_id && <Link className={linkClass} href={`/graph?vendor=${record.vendor_id}`}>Graph</Link>}
        {record.document_id && <Link className={linkClass} href={`/documents/${record.document_id}`}>Source document</Link>}
      </p>
    </div>
  );
}

function Passage({ evidence }: { evidence: Evidence }) {
  const [content, setContent] = useState<DocumentContent | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<DocumentContent>(`/api/documents/${encodeURIComponent(evidence.document_id!)}/content`)
      .then(setContent).catch((e) => setError(e.message));
  }, [evidence.document_id]);
  if (error) return <ErrorNote message={error} />;
  if (!content) return <Loading />;
  const chunk = content.chunks.find((c) => c.id === evidence.source_id);
  const page = chunk && content.pages.find((p) => p.page === chunk.page && p.locator === chunk.locator);
  // Character offsets count code points, so slice an array of them.
  const letters = Array.from(page?.text ?? "");
  return (
    <div className="space-y-3 text-sm">
      {evidence.quote && <q className="block">{evidence.quote}</q>}
      {chunk && page ? (
        <>
          <p className="text-xs uppercase text-neutral-600 dark:text-neutral-400">{content.document.filename} · {page.locator}</p>
          <p className="whitespace-pre-wrap break-words">
            {letters.slice(0, chunk.char_start).join("")}
            <mark className="bg-amber-200 text-neutral-900">{letters.slice(chunk.char_start, chunk.char_end).join("")}</mark>
            {letters.slice(chunk.char_end).join("")}
          </p>
        </>
      ) : (
        <p>The cited passage is no longer in this document. It may have been processed again.</p>
      )}
      <Link className={linkClass} href={`/documents/${evidence.document_id}?chunk=${evidence.source_id}`}>Open the document</Link>
    </div>
  );
}
