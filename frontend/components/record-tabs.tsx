"use client";

import { useState } from "react";
import { Tabs } from "@/components/ui";
import { DataTable, type Column } from "@/components/data-table";
import { invoiceColumns, orderColumns, paymentColumns, transactionColumns } from "@/components/record-columns";

const TABS = {
  transactions: ["Transactions", transactionColumns],
  "purchase-orders": ["Purchase orders", orderColumns],
  invoices: ["Invoices", invoiceColumns],
  payments: ["Payments", paymentColumns],
} as const;

export function RecordTabs({ vendorId, reloadKey }: { vendorId?: string; reloadKey?: number }) {
  const [tab, setTab] = useState<keyof typeof TABS>("transactions");
  const columns = TABS[tab][1] as unknown as Column<{ id: string }>[];
  return (
    <Tabs label="Record type" current={tab} onChange={setTab}
      tabs={Object.entries(TABS).map(([key, [label]]) => [key as keyof typeof TABS, label])}>
      <DataTable key={tab} url={`/api/${tab}${vendorId ? `?vendor_id=${vendorId}` : ""}`}
        columns={columns} reloadKey={reloadKey} empty="No records yet." />
    </Tabs>
  );
}
