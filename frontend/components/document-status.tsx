const LABELS: Record<string, string> = {
  uploaded: "Waiting",
  extracting: "Processing",
  ready: "Ready",
  needs_review: "Needs review",
  failed: "Failed",
};

export function DocumentStatus({ status }: { status: string }) {
  const tone =
    status === "failed" ? "text-red-600 dark:text-red-400"
    : status === "needs_review" ? "text-amber-700 dark:text-amber-400"
    : "";
  return <span className={tone}>{LABELS[status] ?? status}</span>;
}
