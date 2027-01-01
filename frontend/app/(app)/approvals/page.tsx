"use client";

import { useEffect, useState } from "react";
import { CaseCard } from "@/components/case-card";
import { ErrorNote, Loading } from "@/components/states";
import { PageHeader } from "@/components/ui";
import { api } from "@/services/api";
import type { PendingApproval } from "@/types/api";

export default function ApprovalsPage() {
  const [queue, setQueue] = useState<PendingApproval[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<PendingApproval[]>("/api/approvals").then(setQueue).catch((e) => setError(e.message));
  }, []);

  return (
    <div className="max-w-5xl space-y-4">
      <PageHeader title="Your answers">These problems are checked and waiting for you to say yes or no.</PageHeader>
      <ErrorNote message={error} />
      {!queue && !error && <Loading />}
      {queue && !queue.length && <p className="card">Nothing is waiting. Well done!</p>}
      {queue?.map((q) => <CaseCard key={q.id} item={q.case} action="Give your answer" />)}
    </div>
  );
}
