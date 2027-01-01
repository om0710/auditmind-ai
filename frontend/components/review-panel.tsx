"use client";

import { useState } from "react";
import { day } from "@/components/format";
import { STATUS } from "@/components/plain";
import { useSession } from "@/components/session";
import { ErrorNote, roleLabel } from "@/components/states";
import { api } from "@/services/api";
import type { Approval } from "@/types/api";

// The only place a case is decided. No agent can do this.
export function ReviewPanel({ approvals, version, onDone }: { approvals: Approval[]; version: number; onDone: () => void }) {
  const { me } = useSession();
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!approvals.length) return null;

  const open = approvals.find((a) => a.status === "pending");
  const mayDecide = me?.permissions.includes("approvals:decide");
  const enough = open?.level === "auditor" || me?.roles.includes("audit_manager");

  async function decide(decision: string) {
    setBusy(true);
    setError("");
    try {
      await api(`/api/approvals/${open!.id}/decision`, { method: "POST", body: { decision, comment, version } });
      setComment("");
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card space-y-3 ring-2 ring-lilac" aria-labelledby="review">
      <h2 id="review" className="text-lg font-medium">Your answer</h2>
      <ul className="space-y-1 text-sm">
        {approvals.filter((a) => a.status !== "pending").map((a) => (
          <li key={a.id}>
            {STATUS[a.status === "evidence_requested" ? "investigating" : a.status] ?? roleLabel(a.status)}{a.decided_at && ` on ${day(a.decided_at)}`}{a.comment && `: ${a.comment}`}
          </li>
        ))}
      </ul>
      {open && !mayDecide && <p className="text-sm">{me?.read_only ? "This is a view-only demo, so the answer buttons are switched off." : "Waiting for an answer. Your role cannot answer."}</p>}
      {open && mayDecide && (
        <>
          <p className="text-sm">
            {enough ? "Look at the proof below, then choose one." : "Only the audit manager can answer this one."}
          </p>
          {enough && (
            <label className="block">
              <span className="label">Why? (needed for "No" and "Look again")</span>
              <textarea className="input" rows={3} maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} />
            </label>
          )}
          <div className="flex flex-wrap gap-2">
            {enough && (
              <>
                <button className="button" disabled={busy} onClick={() => decide("approve")}>Yes, it is a problem</button>
                <button className="button-quiet" disabled={busy} onClick={() => decide("reject")}>No, it is fine</button>
                <button className="button-quiet" disabled={busy} onClick={() => decide("request_evidence")}>Not sure, look again</button>
              </>
            )}
            {!enough && <button className="button-quiet" disabled={busy} onClick={() => decide("escalate")}>Send to the manager</button>}
          </div>
        </>
      )}
      <ErrorNote message={error} />
    </section>
  );
}
