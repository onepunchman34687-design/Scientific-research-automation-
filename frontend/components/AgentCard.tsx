"use client";

import type { Agent } from "@/lib/types";
import { formatDate, formatDuration } from "@/lib/api";
import { ArrowUpRight, Bot, CheckCircle2, Loader2, XCircle } from "lucide-react";
import { StatusBadge } from "./ui";

const LABELS: Record<string, string> = {
  research_lead: "Research Lead",
  literature_review: "Literature Review",
  data_analysis: "Data Analysis",
  hypothesis_generation: "Hypothesis Generation",
  experiment: "Experiment",
  critic: "Critic",
  report: "Report Generation",
};

export function AgentCard({
  agent,
  onInspect,
  highlight,
}: {
  agent: Agent;
  onInspect: (agentName: string) => void;
  highlight?: boolean;
}) {
  const running = agent.execution_status === "running";
  const done = agent.execution_status === "completed";
  const failed = agent.execution_status === "failed";
  const icon = running ? (
    <Loader2 size={14} className="animate-spin text-accent-soft" />
  ) : done ? (
    <CheckCircle2 size={14} className="text-mint" />
  ) : failed ? (
    <XCircle size={14} className="text-rose-400" />
  ) : (
    <Bot size={14} className="text-slate-500" />
  );

  return (
    <div
      className={`group relative flex flex-col overflow-hidden rounded-2xl border bg-ink-800/60 p-4 shadow-panel transition ${
        highlight ? "border-accent/40 ring-1 ring-accent/20" : "border-white/[0.06] hover:border-white/[0.12]"
      }`}
    >
      {running && (
        <span className="absolute inset-x-0 top-0 h-0.5 overflow-hidden">
          <span className="block h-full w-1/2 animate-[slide_1.4s_linear_infinite] bg-gradient-to-r from-transparent via-accent to-transparent" />
        </span>
      )}
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg border border-white/10 bg-ink-900 text-[11px] font-semibold text-slate-400">
            {String(agent.agent_order).padStart(2, "0")}
          </span>
          <div>
            <p className="text-[11px] uppercase tracking-[0.12em] text-slate-500">Agent</p>
            <h3 className="text-sm font-semibold text-slate-100">{LABELS[agent.agent_name] || agent.agent_name}</h3>
          </div>
        </div>
        {icon}
      </div>

      <p className="mt-2 line-clamp-2 min-h-[32px] text-xs leading-relaxed text-slate-400">{agent.responsibility}</p>

      <div className="mt-3 flex items-center justify-between gap-2">
        <StatusBadge status={agent.execution_status} />
        {agent.revision > 0 && (
          <span className="text-[10px] uppercase tracking-wide text-amber-300/80">rev {agent.revision}</span>
        )}
      </div>

      <p className="mt-3 line-clamp-3 min-h-[48px] text-xs leading-relaxed text-slate-300">
        {agent.error_message ? (
          <span className="text-rose-300">{agent.error_message}</span>
        ) : (
          agent.summary || <span className="text-slate-600">Waiting to execute.</span>
        )}
      </p>

      <div className="mt-3 flex items-center justify-between border-t border-white/[0.05] pt-3 text-[10px] text-slate-500">
        <span>
          {running
            ? `Started ${formatDate(agent.started_at)}`
            : done
              ? `Took ${formatDuration(agent.started_at, agent.completed_at)}`
              : "Not started"}
        </span>
        <button
          onClick={() => onInspect(agent.agent_name)}
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-[11px] font-medium text-slate-400 transition hover:bg-white/5 hover:text-slate-100"
        >
          Inspect <ArrowUpRight size={12} />
        </button>
      </div>
    </div>
  );
}
