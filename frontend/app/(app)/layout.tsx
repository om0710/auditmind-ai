"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Icon } from "@/components/icons";
import { useSession } from "@/components/session";
import { Loading, roleLabel } from "@/components/states";

type Item = { href: string; label: string; icon: string; permission?: string };
const MAIN: Item[] = [
  { href: "/", label: "Home", icon: "home" },
  { href: "/cases", label: "Problems", icon: "alert", permission: "records:read" },
  { href: "/approvals", label: "Your answers", icon: "check", permission: "approvals:decide" },
  { href: "/vendors", label: "Sellers", icon: "store", permission: "records:read" },
  { href: "/graph", label: "Who is linked", icon: "link", permission: "records:read" },
];
const MORE: Item[] = [
  { href: "/records", label: "Bills and orders", icon: "bill", permission: "records:read" },
  { href: "/documents", label: "Files", icon: "file", permission: "records:read" },
  { href: "/search", label: "Search files", icon: "search", permission: "records:read" },
  { href: "/audit-log", label: "History", icon: "clock", permission: "audit:read" },
  { href: "/users", label: "Users", icon: "users", permission: "users:manage" },
];

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { me, loading } = useSession();
  const path = usePathname();
  const [menu, setMenu] = useState(false); // small screens only
  useEffect(() => setMenu(false), [path]);
  const here = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));
  const page = [...MAIN, ...MORE].find((n) => here(n.href));

  if (loading) return <Loading />;
  if (!me) return <p className="p-8 text-sm">The server did not answer. Check that the API is running (make api) and that demo data exists (make seed).</p>;

  const links = (items: Item[]) =>
    items.filter((n) => !n.permission || me.permissions.includes(n.permission))
      // The public demo has no graph database.
      .filter((n) => !(me.read_only && n.href === "/graph")).map((n) => (
      <Link key={n.href} href={n.href} aria-current={here(n.href) ? "page" : undefined}
        className="flex items-center gap-4 rounded-2xl px-4 py-2.5 text-base hover:bg-white/10 aria-[current=page]:bg-white/10 aria-[current=page]:text-lilac">
        <Icon name={n.icon} />
        {n.label}
      </Link>
    ));

  return (
    <div className="min-h-screen md:flex md:gap-2 md:p-3">
      <title>{page ? `${page.label} · AuditMind AI` : "AuditMind AI"}</title>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:bg-lime focus:p-2">Skip to content</a>
      <aside className="m-3 rounded-3xl bg-ink p-4 text-white md:sticky md:top-3 md:m-0 md:h-[calc(100dvh-1.5rem)] md:w-64 md:shrink-0 md:overflow-y-auto">
        <div className="flex items-center justify-between gap-2 px-3 py-2">
          <p className="font-serif text-3xl">AuditMind</p>
          <button className="rounded-xl bg-white/10 px-3 py-1.5 text-sm md:hidden" aria-expanded={menu} aria-controls="menu" onClick={() => setMenu(!menu)}>Menu</button>
        </div>
        <div id="menu" className={`${menu ? "block" : "hidden"} md:block`}>
          <div className="my-4 rounded-2xl bg-white/10 px-4 py-3">
            <p className="text-sm leading-snug">{me.organization_name}</p>
            <p className="text-xs text-white/60">{me.roles.map(roleLabel).join(", ")}</p>
          </div>
          <nav aria-label="Main" className="flex flex-col gap-1">{links(MAIN)}</nav>
          <p className="mt-6 mb-1 px-4 text-xs text-white/50">Records</p>
          <nav aria-label="Records" className="flex flex-col gap-1">{links(MORE)}</nav>
        </div>
      </aside>
      <main id="main" className="min-w-0 flex-1 p-3 md:px-5 md:py-4">
        {me.is_demo && (
          <p className="mb-4 inline-block rounded-full bg-amber-200 px-4 py-1 text-sm text-amber-950">
            Practice data: every company, person and number here is made up.
          </p>
        )}
        {me.read_only && (
          <p className="mb-4 rounded-2xl bg-indigo-50 px-4 py-3 text-sm">
            <strong>View-only demo.</strong> Look around as much as you like. Nothing can be changed.
          </p>
        )}
        {children}
      </main>
    </div>
  );
}
