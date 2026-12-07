"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  Activity,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  FileText,
  FolderKanban,
  PauseCircle,
  PlusCircle,
  RotateCcw,
  XCircle,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AppShell } from "@/components/AppShell";
import { EngineBadge } from "@/components/EngineBadge";
import { buttonPrimary, EmptyState, ErrorNote, Panel, Spinner, StatCard, StatusBadge } from "@/components/ui";
import { apiGet, formatDate } from "@/lib/api";
import type { DashboardStats } from "@/lib/types";

const STATUS_COLORS: Record<string, string> = {
  completed: "#39d9b8",
  running: "#6d8bff",
  draft: "#64748b",
  failed: "#fb7185",
  awaiting_approval: "#fbbf24",
  cancelled: "#94a3b8",
};

export default function DashboardPage() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiGet<DashboardStats>("/api/research/stats")
      .then(setStats)
      .catch((err: Error) => setError(err.message));
  }, []);

  return (
    <AppShell>
      <div className="animate-fade-in space-y-6">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-[10px] uppercase tracking-[0.24em] text-slate-500">Research control room</p>
            <h1 className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-50">Dashboard</h1>
            <p className="mt-1 max-w-xl text-xs leading-relaxed text-slate-400">
              Seven agents plan, retrieve, analyse, hypothesise, experiment, critique and report — with every result
              traceable to its evidence.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <EngineBadge />
            <Link href="/research/new" className={buttonPrimary}>
              <PlusCircle size={16} /> New research
            </Link>
          </div>
        </header>

        {error && <ErrorNote message={error} />}
        {!stats && !error && <Spinner label="Loading research statistics" />}

        {stats && (
          <>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
              <StatCard label="Total projects" value={stats.total} icon={<FolderKanban size={15} />} hint="All research records" />
              <StatCard
                label="Completed"
                value={stats.completed}
                icon={<CheckCircle2 size={15} />}
                accent="text-mint"
                hint={`${stats.reports_generated} reports generated`}
              />
              <StatCard label="Active sessions" value={stats.active} icon={<Activity size={15} />} accent="text-accent-soft" hint="Executing now" />
              <StatCard
                label="Awaiting approval"
                value={stats.awaiting_approval}
                icon={<PauseCircle size={15} />}
                accent="text-amber-300"
                hint="Human-in-the-loop gates"
              />
              <StatCard label="Failed" value={stats.failed} icon={<XCircle size={15} />} accent="text-rose-300" hint="Retryable from checkpoint" />
            </div>

            <div className="grid gap-4 lg:grid-cols-[1.15fr_0.85fr]">
              <Panel
                title="Research activity"
                subtitle="Project status distribution across your workspace."
                action={
                  <div className="flex items-center gap-3 text-[11px] text-slate-500">
                    <span className="inline-flex items-center gap-1.5">
                      <BookOpen size={12} /> {stats.papers_retrieved} papers
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <FileText size={12} /> {stats.reports_generated} reports
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <RotateCcw size={12} /> {stats.total_revisions} revisions
                    </span>
                  </div>
                }
              >
                {stats.status_breakdown.length === 0 ? (
                  <EmptyState title="No research yet" description="Create your first research project to start the pipeline." />
                ) : (
                  <div className="h-56 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={stats.status_breakdown} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" vertical={false} />
                        <XAxis
                          dataKey="status"
                          tick={{ fill: "#7c8298", fontSize: 10 }}
                          tickFormatter={(value: string) => value.replace(/_/g, " ")}
                          axisLine={false}
                          tickLine={false}
                        />
                        <YAxis tick={{ fill: "#7c8298", fontSize: 10 }} allowDecimals={false} axisLine={false} tickLine={false} />
                        <Tooltip
                          cursor={{ fill: "rgba(255,255,255,0.03)" }}
                          contentStyle={{
                            background: "#111524",
                            border: "1px solid rgba(255,255,255,0.08)",
                            borderRadius: 12,
                            fontSize: 11,
                            color: "#e2e8f0",
                          }}
                        />
                        <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                          {stats.status_breakdown.map((entry) => (
                            <Cell key={entry.status} fill={STATUS_COLORS[entry.status] || "#64748b"} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </Panel>

              <Panel title="Pipeline" subtitle="Every run advances through the same auditable sequence.">
                <ol className="space-y-2">
                  {[
                    ["Research Lead", "scopes question, objectives, methodology"],
                    ["Literature Review", "live OpenAlex · Semantic Scholar · Crossref"],
                    ["Data Analysis", "profiling, quality, non-destructive cleaning"],
                    ["Hypothesis", "H0/H1 with variable roles"],
                    ["Experiment", "assumption-aware statistical tests"],
                    ["Critic", "independent approval or revision"],
                    ["Report", "16-section PDF + Markdown"],
                  ].map(([name, description], index) => (
                    <li key={name} className="flex items-start gap-3">
                      <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md border border-white/10 bg-ink-900 text-[10px] text-slate-400">
                        {index + 1}
                      </span>
                      <div>
                        <p className="text-xs font-medium text-slate-200">{name}</p>
                        <p className="text-[11px] leading-relaxed text-slate-500">{description}</p>
                      </div>
                    </li>
                  ))}
                </ol>
              </Panel>
            </div>

            <Panel
              title="Recent research"
              subtitle="Jump back into an investigation."
              action={
                <Link href="/history" className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-100">
                  View all <ArrowRight size={12} />
                </Link>
              }
            >
              {stats.recent.length === 0 ? (
                <EmptyState
                  title="No research projects yet"
                  description="Start with a research question. A dataset is optional — without one the pipeline performs a literature-based synthesis."
                  action={
                    <Link href="/research/new" className={buttonPrimary}>
                      <PlusCircle size={15} /> Start research
                    </Link>
                  }
                  icon={<FolderKanban size={26} />}
                />
              ) : (
                <ul className="divide-y divide-white/[0.05]">
                  {stats.recent.map((project) => (
                    <li key={project.id}>
                      <Link
                        href={`/research/${project.id}`}
                        className="flex flex-wrap items-center justify-between gap-3 py-3 transition hover:opacity-90"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm font-medium text-slate-200">{project.research_title}</p>
                          <p className="mt-0.5 line-clamp-1 text-[11px] text-slate-500">{project.research_question}</p>
                        </div>
                        <div className="flex items-center gap-3">
                          <span className="hidden text-[11px] text-slate-500 sm:inline">{formatDate(project.updated_at)}</span>
                          <StatusBadge status={project.status} />
                        </div>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
          </>
        )}
      </div>
    </AppShell>
  );
}
