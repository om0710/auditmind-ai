"use client";

import Link from "next/link";
import { useState } from "react";
import { DocumentStatus } from "@/components/document-status";
import { DataTable } from "@/components/data-table";
import { day } from "@/components/format";
import { useSession } from "@/components/session";
import { PageHeader } from "@/components/ui";
import { ErrorNote, roleLabel } from "@/components/states";
import { api, download } from "@/services/api";
import type { Document, Upload } from "@/types/api";

const KINDS = ["invoice", "purchase_order", "contract", "policy", "payment_register", "vendor_master", "other"];

export default function DocumentsPage() {
  const { me } = useSession();
  const [kind, setKind] = useState("");
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function upload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const saved = await api<Upload>("/api/documents/upload", { method: "POST", body: new FormData(form) });
      setMessage(saved.duplicate ? `Already stored as ${saved.filename}.` : `Uploaded ${saved.filename}.`);
      form.reset();
      setVersion((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="max-w-5xl space-y-4">
      <PageHeader title="Files">Papers such as bills, contracts and rules. Upload one and its words are read for you.</PageHeader>
      {me?.permissions.includes("documents:upload") && (
        <form onSubmit={upload} className="card flex flex-wrap items-end gap-3">
          <label>
            <span className="label">Kind</span>
            <select className="input" name="kind">
              {KINDS.map((k) => <option key={k} value={k}>{roleLabel(k)}</option>)}
            </select>
          </label>
          <label>
            <span className="label">File (PDF, DOCX, XLSX, CSV, PNG, JPG)</span>
            <input className="input" type="file" name="file" accept=".pdf,.docx,.xlsx,.csv,.png,.jpg,.jpeg" required />
          </label>
          <button className="button" disabled={busy}>Upload</button>
          {message && <p role="status" className="w-full text-sm">{message}</p>}
        </form>
      )}
      <ErrorNote message={error} />
      <p className="text-sm text-neutral-600 dark:text-neutral-400">Reading takes a few seconds. Open a file to see the words that were read.</p>
      <label className="block max-w-xs">
        <span className="label">Show</span>
        <select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">All kinds</option>
          {KINDS.map((k) => <option key={k} value={k}>{roleLabel(k)}</option>)}
        </select>
      </label>
      <DataTable<Document>
        url={`/api/documents${kind ? `?kind=${kind}` : ""}`}
        reloadKey={version}
        empty="No documents yet."
        columns={[
          { label: "File", cell: (d) => <Link className="break-all text-indigo-600 underline dark:text-indigo-400" href={`/documents/${d.id}`}>{d.filename}</Link> },
          { label: "Status", cell: (d) => <DocumentStatus status={d.status} /> },
          { label: "Kind", cell: (d) => roleLabel(d.kind) },
          { label: "Added", cell: (d) => day(d.created_at) },
          { label: "Size", cell: (d) => `${(d.size_bytes / 1024).toFixed(1)} KB`, numeric: true },
          {
            label: "Action",
            cell: (d) => (
              <button className="button-quiet" aria-label={`Download ${d.filename}`}
                onClick={() => download(`/api/documents/${d.id}/file`, d.filename).catch((e) => setError(e.message))}>
                Download
              </button>
            ),
          },
        ]}
      />
    </div>
  );
}
