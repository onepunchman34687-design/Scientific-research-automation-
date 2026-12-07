"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import {
  Beaker,
  FlaskConical,
  GitCompare,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  PlusCircle,
  Settings,
  X,
} from "lucide-react";
import { useAuth } from "@/lib/auth";
import { Spinner } from "./ui";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/research/new", label: "New research", icon: PlusCircle },
  { href: "/history", label: "Research history", icon: History },
  { href: "/compare", label: "Compare studies", icon: GitCompare },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { user, loading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);

  useEffect(() => {
    setOpen(false);
  }, [pathname]);

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-ink-950">
        <Spinner label="Restoring session" />
      </div>
    );
  }
  if (!user) return null;

  const sidebar = (
    <div className="flex h-full flex-col gap-6">
      <Link href="/" className="flex items-center gap-3 px-1">
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-accent to-mint text-ink-950">
          <FlaskConical size={18} strokeWidth={2.4} />
        </span>
        <span>
          <span className="block text-sm font-semibold tracking-wide text-slate-100">Aperture</span>
          <span className="block text-[10px] uppercase tracking-[0.22em] text-slate-500">Research OS</span>
        </span>
      </Link>

      <nav className="flex flex-1 flex-col gap-1">
        {NAV.map((item) => {
          const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition ${
                active
                  ? "bg-white/[0.07] text-slate-100 ring-1 ring-inset ring-white/10"
                  : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-200"
              }`}
            >
              <Icon size={16} className={active ? "text-accent-soft" : "text-slate-500 group-hover:text-slate-300"} />
              {item.label}
            </Link>
          );
        })}
      </nav>

      <div className="rounded-xl border border-white/[0.06] bg-ink-900/60 p-3">
        <p className="truncate text-sm font-medium text-slate-200">{user.username}</p>
        <p className="truncate text-[11px] text-slate-500">{user.email}</p>
        <button
          onClick={() => {
            logout();
            router.replace("/login");
          }}
          className="mt-3 inline-flex items-center gap-2 text-xs text-slate-400 transition hover:text-rose-300"
        >
          <LogOut size={13} /> Sign out
        </button>
      </div>
      <p className="px-1 text-[10px] leading-relaxed text-slate-600">
        Statistics and citations are computed from real data and live APIs. Model-generated interpretation is labelled.
      </p>
    </div>
  );

  return (
    <div className="min-h-screen bg-ink-950 text-slate-200">
      <div className="pointer-events-none fixed inset-0 bg-[radial-gradient(ellipse_at_top_left,rgba(109,139,255,0.12),transparent_55%),radial-gradient(ellipse_at_bottom_right,rgba(57,217,184,0.08),transparent_50%)]" />
      <div className="relative mx-auto flex max-w-[1500px]">
        <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r border-white/[0.05] px-4 py-6 lg:block">
          {sidebar}
        </aside>

        <div className="min-w-0 flex-1">
          <header className="sticky top-0 z-30 flex items-center justify-between border-b border-white/[0.05] bg-ink-950/80 px-4 py-3 backdrop-blur lg:hidden">
            <div className="flex items-center gap-2">
              <Beaker size={16} className="text-accent" />
              <span className="text-sm font-semibold">Aperture</span>
            </div>
            <button
              onClick={() => setOpen(true)}
              className="rounded-lg border border-white/10 p-2 text-slate-300"
              aria-label="Open navigation"
            >
              <Menu size={16} />
            </button>
          </header>

          {open && (
            <div className="fixed inset-0 z-50 lg:hidden">
              <div className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} />
              <div className="absolute left-0 top-0 h-full w-72 border-r border-white/10 bg-ink-900 px-4 py-6">
                <button
                  onClick={() => setOpen(false)}
                  className="mb-4 ml-auto flex rounded-lg border border-white/10 p-2 text-slate-300"
                  aria-label="Close navigation"
                >
                  <X size={16} />
                </button>
                {sidebar}
              </div>
            </div>
          )}

          <main className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-8 lg:py-10">{children}</main>
        </div>
      </div>
    </div>
  );
}
