"use client";

import type { ReactNode } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  Clock,
  Loader2,
  PauseCircle,
  RefreshCw,
  XCircle,
} from "lucide-react";

export function Panel({
  children,
  className = "",
  title,
  subtitle,
  action,
}: {
  children: ReactNode;
  className?: string;
  title?: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section
      className={`rounded-2xl border border-white/[0.06] bg-ink-800/70 shadow-panel backdrop-blur-sm ${className}`}
    >
      {(title || action) && (
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-white/[0.05] px-5 py-4">
          <div>
            {title && <h2 className="text-sm font-semibold tracking-wide text-slate-100">{title}</h2>}
            {subtitle && <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-400">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

const STATUS_STYLES: Record<string, { label: string; className: string; icon: ReactNode }> = {
  draft: { label: "Draft", className: "bg-slate-500/10 text-slate-300 ring-slate-400/20", icon: <CircleDashed size={12} /> },
  queued: { label: "Queued", className: "bg-slate-500/10 text-slate-300 ring-slate-400/20", icon: <Clock size={12} /> },
  running: { label: "Running", className: "bg-accent/10 text-accent-soft ring-accent/30", icon: <Loader2 size={12} className="animate-spin" /> },
  completed: { label: "Completed", className: "bg-mint/10 text-mint ring-mint/25", icon: <CheckCircle2 size={12} /> },
  failed: { label: "Failed", className: "bg-rose-500/10 text-rose-300 ring-rose-400/25", icon: <XCircle size={12} /> },
  cancelled: { label: "Cancelled", className: "bg-slate-500/10 text-slate-400 ring-slate-400/20", icon: <XCircle size={12} /> },
  awaiting_approval: { label: "Awaiting approval", className: "bg-amber-400/10 text-amber-300 ring-amber-400/30", icon: <PauseCircle size={12} /> },
  waiting: { label: "Waiting", className: "bg-slate-500/10 text-slate-400 ring-slate-400/20", icon: <Clock size={12} /> },
  needs_revision: { label: "Needs revision", className: "bg-amber-400/10 text-amber-300 ring-amber-400/25", icon: <RefreshCw size={12} /> },
  approved: { label: "Approved", className: "bg-mint/10 text-mint ring-mint/25", icon: <CheckCircle2 size={12} /> },
  revision_required: { label: "Revision required", className: "bg-amber-400/10 text-amber-300 ring-amber-400/25", icon: <AlertTriangle size={12} /> },
  max_revisions_reached: { label: "Revision limit", className: "bg-orange-500/10 text-orange-300 ring-orange-400/30", icon: <AlertTriangle size={12} /> },
  rejected_insufficient_evidence: { label: "Insufficient evidence", className: "bg-rose-500/10 text-rose-300 ring-rose-400/25", icon: <XCircle size={12} /> },
  pending: { label: "Pending", className: "bg-slate-500/10 text-slate-300 ring-slate-400/20", icon: <Clock size={12} /> },
  approved_by_human: { label: "Approved by reviewer", className: "bg-mint/10 text-mint ring-mint/25", icon: <CheckCircle2 size={12} /> },
  unavailable: { label: "Unavailable", className: "bg-slate-500/10 text-slate-400 ring-slate-400/20", icon: <CircleDashed size={12} /> },
};

export function StatusBadge({ status, className = "" }: { status: string; className?: string }) {
  const style = STATUS_STYLES[status] || {
    label: status.replace(/_/g, " "),
    className: "bg-slate-500/10 text-slate-300 ring-slate-400/20",
    icon: <CircleDashed size={12} />,
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] font-medium ring-1 ring-inset ${style.className} ${className}`}
    >
      {style.icon}
      <span className="capitalize">{style.label}</span>
    </span>
  );
}

export function StatCard({
  label,
  value,
  hint,
  icon,
  accent = "text-slate-100",
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  icon?: ReactNode;
  accent?: string;
}) {
  return (
    <div className="rounded-2xl border border-white/[0.06] bg-ink-800/70 p-4 shadow-panel">
      <div className="flex items-center justify-between">
        <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-slate-500">{label}</p>
        <span className="text-slate-500">{icon}</span>
      </div>
      <p className={`mt-3 text-2xl font-semibold tabular-nums ${accent}`}>{value}</p>
      {hint && <p className="mt-1 text-[11px] text-slate-500">{hint}</p>}
    </div>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-slate-400">
      <Loader2 size={16} className="animate-spin" />
      {label}…
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
  icon,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-white/10 bg-ink-900/40 px-6 py-12 text-center">
      <div className="text-slate-500">{icon}</div>
      <p className="text-sm font-medium text-slate-200">{title}</p>
      {description && <p className="max-w-md text-xs leading-relaxed text-slate-400">{description}</p>}
      {action}
    </div>
  );
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <div className="flex items-start gap-2 rounded-xl border border-rose-500/20 bg-rose-500/[0.06] px-3 py-2.5 text-xs text-rose-200">
      <AlertTriangle size={14} className="mt-0.5 shrink-0" />
      <span>{message}</span>
    </div>
  );
}

export function KeyValue({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-white/[0.04] py-2 last:border-0">
      <span className="text-[11px] uppercase tracking-wide text-slate-500">{label}</span>
      <span className="text-right text-xs text-slate-200">{value}</span>
    </div>
  );
}

export const inputClass =
  "w-full rounded-xl border border-white/10 bg-ink-900/70 px-3.5 py-2.5 text-sm text-slate-100 placeholder:text-slate-600 outline-none transition focus:border-accent/60 focus:ring-2 focus:ring-accent/20";

export const buttonPrimary =
  "inline-flex items-center justify-center gap-2 rounded-xl bg-accent px-4 py-2.5 text-sm font-semibold text-ink-950 transition hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-50";

export const buttonSecondary =
  "inline-flex items-center justify-center gap-2 rounded-xl border border-white/10 bg-white/[0.03] px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-white/20 hover:bg-white/[0.06] disabled:cursor-not-allowed disabled:opacity-50";

export const buttonDanger =
  "inline-flex items-center justify-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-sm font-medium text-rose-200 transition hover:bg-rose-500/20 disabled:opacity-50";
