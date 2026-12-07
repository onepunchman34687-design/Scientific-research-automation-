"use client";

import { useEffect, useMemo, useState } from "react";
import { ArrowRight, GitCompare, Loader2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { buttonPrimary, EmptyState, ErrorNote, inputClass, Panel, Spinner, StatusBadge } from "@/components/ui";
import { apiGet } from "@/lib/api";
import type { Agent, ProjectSummary } from "@/lib/types";

interface CompareResponse {
  left: ProjectSummary;
  right: ProjectSummary;
  agents: { left: Agent[]; right: Agent[] };
  highlight: {
    left: Record<string, any>;
    right: Record<string, any>;
  };
}

const ROWS: { key: string; label: string; format?: (value: any) => React.ReactNode }[] = [
  { key: "hypothesis", label: "Primary hypothesis" },
  { key: "literature_summary", label: "Literature synthesis" },
  { key: "papers", label: "Literature records" },
  { key: "tests", label: "Statistical tests" },
  {
    key: "conclusion",
    label: "Evidence status",
    format: (value) => <span className="capitalize">{String(value || "pending").replace(/_/g, " ")}</span>,
  },
  {
    key: "critic_decision",
    label: "Critic decision",
    format: (value) => <StatusBadge status={String(value || "pending")} />,
  },
  {
    key: "quality",
    label: "Quality rubric",
    format: (value) => (value?.score != null ? `${value.score}/100 (${value.level})` : "—"),
  },
];

export default function ComparePage() {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [left, setLeft] = useState<number | "">("");
  const [right, setRight] = useState<number | "">("");
  const [data, setData] = useState<CompareResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    apiGet<ProjectSummary[]>("/api/research")
      .then((list) => {
        setProjects(list);
        if (list.length >= 2) {
          setLeft(list[1].id);
          setRight(list[0].id);
        }
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  async function compare() {
    if (!left || !right) return;
    setBusy(true);
    setError(null);
    try {
      const response = await apiGet<CompareResponse>(`/api/research/compare?left=${left}&right=${right}`);
      setData(response);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed");
      setData(null);
    } finally {
      setBusy(false);
    }
  }

  const agentRows = useMemo(() => {
    if (!data) return [];
    const names = Array.from(
      new Set([...(data.agents.left || []), ...(data.agents.right || [])].map((agent) => agent.agent_name)),
    );
    return names.map((name) => ({
      name,
      left: data.agents.left.find((agent) => agent.agent_name === name),
      right: data.agents.right.find((agent) => agent.agent_name === name),
    }));
  }, [data]);

  return (
    <AppShell>
      <div className="animate-fade-in space-y-5">
        <header>
          <p className="text-[10px] uppercase tracking-[0.24em] text-slate-500">Side by side</p>
          <h1 className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-50">Compare research sessions</h1>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-400">
            Compare questions, literature findings, hypotheses, methodologies, statistical results and critic decisions
            across two runs.
          </p>
        </header>

        {error && <ErrorNote message={error} />}
        {!projects && !error && <Spinner label="Loading projects" />}

        {projects && projects.length < 2 && (
          <EmptyState
            title="Two completed research projects are needed"
            description="Create and run a second investigation to enable comparison."
            icon={<GitCompare size={24} />}
          />
        )}

        {projects && projects.length >= 2 && (
          <>
            <Panel>
              <div className="grid items-end gap-3 sm:grid-cols-[1fr_auto_1fr_auto]">
                <div>
                  <label className="mb-1.5 block text-[10px] uppercase tracking-wide text-slate-500">Study A</label>
                  <select className={inputClass} value={left} onChange={(event) => setLeft(Number(event.target.value))}>
                    {projects.map((project) => (
                      <option key={project.id} value={project.id} className="bg-ink-900">
                        #{project.id} · {project.research_title.slice(0, 70)}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="hidden pb-3 text-slate-600 sm:block">
                  <ArrowRight size={16} />
                </div>
                <div>
                  <label className="mb-1.5 block text-[10px] uppercase tracking-wide text-slate-500">Study B</label>
                  <select className={inputClass} value={right} onChange={(event) => setRight(Number(event.target.value))}>
                    {projects.map((project) => (
                      <option key={project.id} value={project.id} className="bg-ink-900">
                        #{project.id} · {project.research_title.slice(0, 70)}
                      </option>
                    ))}
                  </select>
                </div>
                <button onClick={compare} disabled={busy || !left || !right} className={buttonPrimary}>
                  {busy ? <Loader2 size={15} className="animate-spin" /> : <GitCompare size={15} />} Compare
                </button>
              </div>
            </Panel>

            {data && (
              <>
                <Panel title={`#${data.left.id} · ${data.left.research_title}`} subtitle={data.left.research_question}>
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={data.left.status} />
                    <StatusBadge status={data.left.approval_status} />
                    <span className="text-[11px] text-slate-500">{data.left.research_domain || "unspecified"}</span>
                  </div>
                </Panel>

                <Panel title="Comparison matrix">
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[720px] text-left text-[12px]">
                      <thead className="text-[10px] uppercase tracking-wide text-slate-500">
                        <tr className="border-b border-white/[0.06]">
                          <th className="w-[150px] px-2 py-2 font-medium">Dimension</th>
                          <th className="px-2 py-2 font-medium">#{data.left.id}</th>
                          <th className="px-2 py-2 font-medium">#{data.right.id}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/[0.04]">
                        <tr>
                          <td className="px-2 py-3 text-slate-500">Research question</td>
                          <td className="px-2 py-3 text-slate-300">{data.left.research_question}</td>
                          <td className="px-2 py-3 text-slate-300">{data.right.research_question}</td>
                        </tr>
                        {ROWS.map((row) => (
                          <tr key={row.key}>
                            <td className="px-2 py-3 align-top text-slate-500">{row.label}</td>
                            <td className="px-2 py-3 align-top text-slate-300">
                              {row.format ? row.format(data.highlight.left[row.key]) : data.highlight.left[row.key] ?? "—"}
                            </td>
                            <td className="px-2 py-3 align-top text-slate-300">
                              {row.format ? row.format(data.highlight.right[row.key]) : data.highlight.right[row.key] ?? "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Panel>

                <Panel title="Agent execution comparison">
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[640px] text-left text-[12px]">
                      <thead className="text-[10px] uppercase tracking-wide text-slate-500">
                        <tr className="border-b border-white/[0.06]">
                          <th className="px-2 py-2 font-medium">Agent</th>
                          <th className="px-2 py-2 font-medium">#{data.left.id}</th>
                          <th className="px-2 py-2 font-medium">#{data.right.id}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/[0.04]">
                        {agentRows.map((row) => (
                          <tr key={row.name}>
                            <td className="px-2 py-2.5 capitalize text-slate-400">{row.name.replace(/_/g, " ")}</td>
                            <td className="px-2 py-2.5">
                              {row.left ? <StatusBadge status={row.left.execution_status} /> : "—"}
                              {row.left?.revision ? (
                                <span className="ml-2 text-[10px] text-amber-300/80">rev {row.left.revision}</span>
                              ) : null}
                            </td>
                            <td className="px-2 py-2.5">
                              {row.right ? <StatusBadge status={row.right.execution_status} /> : "—"}
                              {row.right?.revision ? (
                                <span className="ml-2 text-[10px] text-amber-300/80">rev {row.right.revision}</span>
                              ) : null}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Panel>
              </>
            )}

            {!data && (
              <EmptyState
                title="Choose two studies and compare"
                description="The comparison uses stored agent outputs, hypotheses, statistical results and critic decisions."
                icon={<GitCompare size={24} />}
              />
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
