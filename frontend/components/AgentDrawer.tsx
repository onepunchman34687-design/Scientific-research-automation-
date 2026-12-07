"use client";

import { useEffect, useState } from "react";
import { History, Layers, ListTree, TerminalSquare, X } from "lucide-react";
import { apiGet, formatDate } from "@/lib/api";
import type { AgentDetail } from "@/lib/types";
import { ErrorNote, Spinner, StatusBadge } from "./ui";

const TABS = [
  { key: "overview", label: "Overview", icon: Layers },
  { key: "input", label: "Input", icon: ListTree },
  { key: "output", label: "Output", icon: TerminalSquare },
  { key: "logs", label: "Logs", icon: TerminalSquare },
  { key: "revisions", label: "Revisions", icon: History },
] as const;

type TabKey = (typeof TABS)[number]["key"];

export function AgentDrawer({
  researchId,
  agentName,
  onClose,
}: {
  researchId: number;
  agentName: string;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<AgentDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabKey>("overview");

  useEffect(() => {
    let cancelled = false;
    setDetail(null);
    setError(null);
    apiGet<AgentDetail>(`/api/research/${researchId}/agents/${agentName}`)
      .then((data) => {
        if (!cancelled) setDetail(data);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [researchId, agentName]);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  const agent = detail?.agent;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} />
      <aside className="relative flex h-full w-full max-w-2xl flex-col border-l border-white/10 bg-ink-900 shadow-2xl">
        <header className="flex items-start justify-between gap-4 border-b border-white/[0.06] px-5 py-4">
          <div>
            <p className="text-[10px] uppercase tracking-[0.2em] text-slate-500">Agent execution</p>
            <h2 className="mt-1 text-lg font-semibold capitalize text-slate-100">
              {agentName.replace(/_/g, " ")}
            </h2>
            {agent && (
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <StatusBadge status={agent.execution_status} />
                <span className="text-[11px] text-slate-500">attempt {agent.attempt}</span>
                {agent.revision > 0 && <span className="text-[11px] text-amber-300/90">revision {agent.revision}</span>}
              </div>
            )}
          </div>
          <button
            onClick={onClose}
            className="rounded-lg border border-white/10 p-2 text-slate-400 transition hover:text-slate-100"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </header>

        <div className="flex flex-wrap gap-1 border-b border-white/[0.06] px-5 py-2">
          {TABS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.key}
                onClick={() => setTab(item.key)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  tab === item.key ? "bg-white/[0.08] text-slate-100" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Icon size={13} /> {item.label}
              </button>
            );
          })}
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-5 text-sm">
          {error && <ErrorNote message={error} />}
          {!detail && !error && <Spinner label="Loading agent record" />}
          {detail && agent && (
            <>
              {tab === "overview" && (
                <div className="space-y-5">
                  <p className="text-xs leading-relaxed text-slate-400">{agent.responsibility}</p>
                  <div className="rounded-xl border border-white/[0.06] bg-ink-800/50 p-3">
                    <p className="text-[10px] uppercase tracking-wide text-slate-500">Execution summary</p>
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-200">{agent.summary || "No summary recorded."}</p>
                  </div>
                  {agent.error_message && <ErrorNote message={agent.error_message} />}
                  <dl className="grid grid-cols-2 gap-3 text-xs">
                    <div className="rounded-lg border border-white/[0.05] p-3">
                      <dt className="text-[10px] uppercase text-slate-500">Started</dt>
                      <dd className="mt-1 text-slate-200">{formatDate(agent.started_at)}</dd>
                    </div>
                    <div className="rounded-lg border border-white/[0.05] p-3">
                      <dt className="text-[10px] uppercase text-slate-500">Completed</dt>
                      <dd className="mt-1 text-slate-200">{formatDate(agent.completed_at)}</dd>
                    </div>
                  </dl>
                  <div>
                    <p className="text-[10px] uppercase tracking-wide text-slate-500">Tools used</p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {(agent.tools_used || []).length ? (
                        agent.tools_used!.map((tool) => (
                          <span
                            key={tool}
                            className="rounded-md border border-white/10 bg-white/[0.03] px-2 py-1 text-[10px] text-slate-300"
                          >
                            {tool}
                          </span>
                        ))
                      ) : (
                        <span className="text-xs text-slate-500">No tools recorded.</span>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {tab === "input" && (
                <pre className="max-h-full overflow-auto rounded-xl border border-white/[0.06] bg-ink-950/70 p-4 text-[11px] leading-relaxed text-slate-300">
                  {JSON.stringify(agent.input_data ?? { note: "No input recorded." }, null, 2)}
                </pre>
              )}

              {tab === "output" && (
                <pre className="overflow-auto rounded-xl border border-white/[0.06] bg-ink-950/70 p-4 text-[11px] leading-relaxed text-slate-300">
                  {JSON.stringify(agent.output_data ?? { note: "No output recorded." }, null, 2)}
                </pre>
              )}

              {tab === "logs" && (
                <div className="space-y-2">
                  {detail.logs.length === 0 && <p className="text-xs text-slate-500">No log entries for this agent.</p>}
                  {detail.logs.map((log) => (
                    <div key={log.id} className="rounded-lg border border-white/[0.05] bg-ink-800/40 p-3">
                      <div className="flex items-center justify-between text-[10px] uppercase tracking-wide text-slate-500">
                        <span className={log.level === "error" ? "text-rose-300" : log.level === "warning" ? "text-amber-300" : ""}>
                          {log.event_type}
                        </span>
                        <span>{formatDate(log.timestamp)}</span>
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-slate-300">{log.message}</p>
                    </div>
                  ))}
                </div>
              )}

              {tab === "revisions" && (
                <div className="space-y-3">
                  {detail.revision_history.length === 0 && (
                    <p className="text-xs text-slate-500">This agent has not been asked to revise its work.</p>
                  )}
                  {detail.revision_history.map((entry) => (
                    <div key={`${entry.cycle}-${entry.at}`} className="rounded-xl border border-amber-400/20 bg-amber-400/[0.04] p-3">
                      <p className="text-[11px] font-medium text-amber-200">Revision cycle {entry.cycle}</p>
                      <p className="mt-1 text-[11px] text-slate-400">{formatDate(entry.at)}</p>
                      <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-slate-300">
                        {entry.issues.map((issue, index) => (
                          <li key={index}>{issue}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
