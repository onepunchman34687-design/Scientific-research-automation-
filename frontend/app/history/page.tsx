"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowRight, Download, FileText, FolderKanban, RefreshCw, Search, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  buttonSecondary,
  EmptyState,
  ErrorNote,
  inputClass,
  Panel,
  Spinner,
  StatusBadge,
} from "@/components/ui";
import { apiDelete, apiGet, downloadReport, formatDate } from "@/lib/api";
import type { ProjectSummary } from "@/lib/types";

const FILTERS = [
  { value: "", label: "All" },
  { value: "completed", label: "Completed" },
  { value: "running", label: "Running" },
  { value: "awaiting_approval", label: "Awaiting approval" },
  { value: "failed", label: "Failed" },
  { value: "draft", label: "Draft" },
];

export default function HistoryPage() {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const params = new URLSearchParams();
      if (filter) params.set("status", filter);
      if (query.trim()) params.set("q", query.trim());
      const data = await apiGet<ProjectSummary[]>(`/api/research?${params.toString()}`);
      setProjects(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load research history");
    }
  }, [filter, query]);

  useEffect(() => {
    load();
  }, [load]);

  const totalByStatus = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const project of projects || []) counts[project.status] = (counts[project.status] || 0) + 1;
    return counts;
  }, [projects]);

  async function remove(id: number) {
    if (!window.confirm("Delete this research project and all of its agent records, datasets and reports?")) return;
    setBusyId(id);
    try {
      await apiDelete(`/api/research/${id}`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <AppShell>
      <div className="animate-fade-in space-y-5">
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="text-[10px] uppercase tracking-[0.24em] text-slate-500">Archive</p>
            <h1 className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-50">Research history</h1>
            <p className="mt-1 text-xs text-slate-400">Reopen completed work, inspect historical agent output or download reports.</p>
          </div>
          <Link href="/compare" className={buttonSecondary}>
            Compare two studies <ArrowRight size={14} />
          </Link>
        </header>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[220px] flex-1">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
            <input
              className={`${inputClass} pl-9`}
              placeholder="Search titles and questions"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
          <div className="flex flex-wrap gap-1">
            {FILTERS.map((item) => (
              <button
                key={item.value}
                onClick={() => setFilter(item.value)}
                className={`rounded-lg px-3 py-2 text-[11px] font-medium transition ${
                  filter === item.value
                    ? "bg-white/[0.08] text-slate-100 ring-1 ring-inset ring-white/10"
                    : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-200"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
          <button onClick={load} className={buttonSecondary} aria-label="Refresh">
            <RefreshCw size={14} />
          </button>
        </div>

        {error && <ErrorNote message={error} />}
        {!projects && !error && <Spinner label="Loading research history" />}

        {projects && (
          <Panel>
            {projects.length === 0 ? (
              <EmptyState
                title="No matching research"
                description="Adjust the filters, or start a new investigation."
                icon={<FolderKanban size={24} />}
              />
            ) : (
              <>
                <p className="mb-3 text-[11px] text-slate-500">
                  {projects.length} project{projects.length === 1 ? "" : "s"} shown
                  {Object.keys(totalByStatus).length > 0 &&
                    ` · ${Object.entries(totalByStatus)
                      .map(([status, count]) => `${status.replace(/_/g, " ")} ${count}`)
                      .join(", ")}`}
                </p>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[840px] text-left text-[12px]">
                    <thead className="text-[10px] uppercase tracking-wide text-slate-500">
                      <tr className="border-b border-white/[0.06]">
                        <th className="px-2 py-2 font-medium">Research</th>
                        <th className="px-2 py-2 font-medium">Domain</th>
                        <th className="px-2 py-2 font-medium">Status</th>
                        <th className="px-2 py-2 font-medium">Revisions</th>
                        <th className="px-2 py-2 font-medium">Updated</th>
                        <th className="px-2 py-2 text-right font-medium">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.04]">
                      {projects.map((project) => (
                        <tr key={project.id} className="group hover:bg-white/[0.02]">
                          <td className="max-w-[320px] px-2 py-3">
                            <Link href={`/research/${project.id}`} className="block">
                              <p className="truncate font-medium text-slate-200 group-hover:text-white">{project.research_title}</p>
                              <p className="mt-0.5 line-clamp-1 text-[11px] text-slate-500">{project.research_question}</p>
                            </Link>
                          </td>
                          <td className="px-2 py-3 text-slate-400">{project.research_domain || "—"}</td>
                          <td className="px-2 py-3">
                            <StatusBadge status={project.status} />
                          </td>
                          <td className="px-2 py-3 text-slate-400">{project.revision_count}</td>
                          <td className="px-2 py-3 text-slate-500">{formatDate(project.updated_at)}</td>
                          <td className="px-2 py-3">
                            <div className="flex items-center justify-end gap-1">
                              <Link
                                href={`/research/${project.id}`}
                                className="rounded-md p-1.5 text-slate-400 hover:bg-white/5 hover:text-slate-100"
                                title="Open workspace"
                              >
                                <ArrowRight size={14} />
                              </Link>
                              <Link
                                href={`/research/${project.id}/report`}
                                className="rounded-md p-1.5 text-slate-400 hover:bg-white/5 hover:text-slate-100"
                                title="View report"
                              >
                                <FileText size={14} />
                              </Link>
                              <button
                                onClick={() => downloadReport(project.id, "pdf").catch(() => setError("Report is not available yet"))}
                                className="rounded-md p-1.5 text-slate-400 hover:bg-white/5 hover:text-slate-100"
                                title="Download PDF"
                              >
                                <Download size={14} />
                              </button>
                              <button
                                onClick={() => remove(project.id)}
                                disabled={busyId === project.id || project.status === "running"}
                                className="rounded-md p-1.5 text-slate-500 hover:bg-rose-500/10 hover:text-rose-300 disabled:opacity-40"
                                title="Delete project"
                              >
                                <Trash2 size={14} />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </Panel>
        )}
      </div>
    </AppShell>
  );
}
