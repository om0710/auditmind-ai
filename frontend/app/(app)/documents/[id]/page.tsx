"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { DocumentStatus } from "@/components/document-status";
import { useSession } from "@/components/session";
import { ErrorNote, Loading, roleLabel } from "@/components/states";
import { api, download } from "@/services/api";
import type { DocumentContent } from "@/types/api";

function Viewer() {
  const { id } = useParams<{ id: string }>();
  const chunkId = useSearchParams().get("chunk");
  const { me } = useSession();
  const [content, setContent] = useState<DocumentContent | null>(null);
  const [error, setError] = useState("");
  const mark = useRef<HTMLElement>(null);
  const url = `/api/documents/${encodeURIComponent(id)}`;

  const load = useCallback(
    () => api<DocumentContent>(`${url}/content`).then(setContent).catch((e) => setError(e.message)),
    [url],
  );
  useEffect(() => {
    load();
  }, [load]);
  // Keep checking while the worker has not finished.
  const status = content?.document.status;
  useEffect(() => {
    if (status !== "uploaded" && status !== "extracting") return;
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [status, load]);
  useEffect(() => {
    mark.current?.scrollIntoView({ block: "center" });
  }, [content, chunkId]);

  if (error) return <ErrorNote message={error} />;
  if (!content) return <Loading />;
  const { document, pages, chunks } = content;
  const cited = chunks.find((c) => c.id === chunkId);

  return (
    <div className="max-w-4xl space-y-4">
      <Link className="text-sm text-indigo-600 underline dark:text-indigo-400" href="/documents">All documents</Link>
      <h1 className="break-all text-xl font-semibold">{document.filename}</h1>
      <p className="text-sm" role="status">
        {roleLabel(document.kind)} · <DocumentStatus status={document.status} />
        {document.ocr_confidence && ` · read by OCR, confidence ${Math.round(Number(document.ocr_confidence))}%`}
      </p>
      {document.note && <p className="card text-sm">{document.note}</p>}
      <div className="flex gap-2">
        <button className="button-quiet" onClick={() => download(`${url}/file`, document.filename).catch((e) => setError(e.message))}>
          Download original
        </button>
        {me?.permissions.includes("documents:upload") && (
          <button className="button-quiet" onClick={() => api(`${url}/reprocess`, { method: "POST" }).then(load).catch((e) => setError(e.message))}>
            Process again
          </button>
        )}
      </div>
      {pages.map((page, index) => {
        // Character offsets count code points, so slice an array of them.
        const letters = Array.from(page.text);
        const here = cited && cited.page === page.page && cited.locator === page.locator;
        return (
          <section key={index} className="card space-y-2" aria-label={page.locator}>
            <h2 className="text-xs uppercase text-neutral-600 dark:text-neutral-400">{page.locator}{page.method === "ocr" && " · OCR"}</h2>
            <p className="whitespace-pre-wrap break-words text-sm">
              {here ? (
                <>
                  {letters.slice(0, cited.char_start).join("")}
                  <mark ref={mark} className="bg-amber-200 text-neutral-900">{letters.slice(cited.char_start, cited.char_end).join("")}</mark>
                  {letters.slice(cited.char_end).join("")}
                </>
              ) : (
                page.text
              )}
            </p>
          </section>
        );
      })}
    </div>
  );
}

export default function DocumentPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Viewer />
    </Suspense>
  );
}
