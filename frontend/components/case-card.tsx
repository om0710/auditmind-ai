import Link from "next/link";
import { money } from "@/components/format";
import { plain, STATUS } from "@/components/plain";
import { Severity } from "@/components/ui";
import type { Case } from "@/types/api";

export function CaseCard({ item, action = "Open" }: { item: Case; action?: string }) {
  return (
    <Link href={`/cases/${item.id}`} className="card group flex flex-wrap items-center gap-x-6 gap-y-3 hover:bg-[#d9ddd8]">
      <div className="min-w-0 flex-1 basis-72 space-y-2">
        <p className="flex flex-wrap items-center gap-2 text-sm text-muted">
          <Severity level={item.severity} />
          <span>{item.number}</span>
          <span aria-hidden>·</span>
          <span>{STATUS[item.status] ?? item.status}</span>
        </p>
        <p className="text-lg font-medium">{plain(item.title)}</p>
      </div>
      {Number(item.exposure) > 0 && (
        <p className="text-right">
          <span className="block text-2xl font-semibold tabular-nums">{money(item.exposure!)}</span>
          <span className="text-sm text-muted">money in question</span>
        </p>
      )}
      <span className="rounded-2xl bg-white px-4 py-2 text-sm font-medium group-hover:bg-lime">{action} →</span>
    </Link>
  );
}
