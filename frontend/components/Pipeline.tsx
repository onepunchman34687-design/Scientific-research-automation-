"use client";

import { Check, Loader2, RotateCcw, X } from "lucide-react";
import type { Agent } from "@/lib/types";

const SHORT: Record<string, string> = {
  research_lead: "Plan",
  literature_review: "Literature",
  data_analysis: "Data",
  hypothesis_generation: "Hypothesis",
  experiment: "Experiment",
  critic: "Critic",
  report: "Report",
};

export function Pipeline({ agents, revisionCount }: { agents: Agent[]; revisionCount: number }) {
  const ordered = [...agents].sort((a, b) => a.agent_order - b.agent_order);
  return (
    <div className="flex flex-wrap items-center gap-1 pb-1">
      {ordered.map((agent, index) => {
        const running = agent.execution_status === "running";
        const done = agent.execution_status === "completed";
        const failed = agent.execution_status === "failed";
        return (
          <div key={agent.agent_name} className="flex items-center gap-1">
            {index > 0 && (
              <span className={`h-px w-4 shrink-0 ${ordered[index - 1].execution_status === "completed" ? "bg-mint/40" : "bg-white/10"}`} />
            )}
            <div
              className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1.5 text-[11px] font-medium transition ${
                failed
                  ? "border-rose-500/30 bg-rose-500/10 text-rose-200"
                  : done
                    ? "border-mint/25 bg-mint/[0.08] text-mint"
                    : running
                      ? "border-accent/40 bg-accent/10 text-accent-soft"
                      : "border-white/[0.07] bg-white/[0.02] text-slate-500"
              }`}
            >
              <span className="flex h-4 w-4 items-center justify-center">
                {running ? (
                  <Loader2 size={11} className="animate-spin" />
                ) : done ? (
                  <Check size={11} />
                ) : failed ? (
                  <X size={11} />
                ) : (
                  <span className="text-[9px]">{index + 1}</span>
                )}
              </span>
              {SHORT[agent.agent_name] || agent.agent_name}
            </div>
          </div>
        );
      })}
      {revisionCount > 0 && (
        <span className="ml-2 inline-flex items-center gap-1 rounded-full border border-amber-400/30 bg-amber-400/10 px-2 py-1 text-[10px] font-medium text-amber-300">
          <RotateCcw size={10} /> revision {revisionCount}
        </span>
      )}
    </div>
  );
}
