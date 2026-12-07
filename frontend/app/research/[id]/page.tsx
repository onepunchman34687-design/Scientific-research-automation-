"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  FileText,
  History,
  Loader2,
  PauseCircle,
  Play,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AgentCard } from "@/components/AgentCard";
import { AgentDrawer } from "@/components/AgentDrawer";
import { Pipeline } from "@/components/Pipeline";
import {
  buttonDanger,
  buttonPrimary,
  buttonSecondary,
  EmptyState,
  ErrorNote,
  inputClass,
  KeyValue,
  Panel,
  Spinner,
  StatusBadge,
} from "@/components/ui";
import { apiGet, apiPost, formatDate, streamProgress } from "@/lib/api";
import type { Agent, ProjectDetail, Results, StatusPayload } from "@/lib/types";

const GATE_LABELS: Record<string, string> = {
  research_plan: "Research plan approval",
  hypothesis: "Hypothesis approval",
  experimental_methodology: "Experimental methodology approval",
  final_report: "Final report review",
};

const STAGE_AGENTS = [
  "research_lead",
  "literature_review",
  "data_analysis",
  "hypothesis_generation",
  "experiment",
  "evidence_synthesis",
  "critic",
  "report",
];

export default function WorkspacePage() {
  const params = useParams<{ id: string }>();
  const researchId = Number(params?.id);
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [status, setStatus] = useState<string>("draft");
  const [pendingGate, setPendingGate] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [inspect, setInspect] = useState<string | null>(null);
  const [results, setResults] = useState<Results | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    if (!Number.isFinite(researchId)) return;
    try {
      const detail = await apiGet<ProjectDetail>(`/api/research/${researchId}`);
      setProject(detail);
      setAgents(detail.agents);
      setStatus(detail.status);
      setPendingGate(detail.pending_gate);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the research project");
    }
  }, [researchId]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    let cancelled = false;
    apiGet<Results>(`/api/research/${researchId}/results`)
      .then((data) => {
        if (!cancelled) setResults(data);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [researchId, status]);

  // Live progress via SSE; falls back to polling if the stream closes early.
  useEffect(() => {
    if (!Number.isFinite(researchId)) return;
    if (status !== "running" && status !== "queued") return;
    const controller = new AbortController();
    abortRef.current = controller;
    streamProgress(
      researchId,
      (payload) => {
        if (Array.isArray(payload.agents)) setAgents(payload.agents);
        setStatus(payload.status);
        setPendingGate(payload.pending_gate);
        if (payload.status !== "running") load();
      },
      controller.signal,
    ).catch(() => undefined);
    const poll = setInterval(() => {
      load();
    }, 4000);
    return () => {
      controller.abort();
      clearInterval(poll);
    };
  }, [researchId, status, load]);

  const stageIndex = useMemo(() => {
    const running = agents.find((agent) => agent.execution_status === "running");
    if (running) return STAGE_AGENTS.indexOf(running.agent_name) + 1;
    const completed = agents.filter((agent) => agent.execution_status === "completed").length;
    return status === "completed" ? 8 : Math.min(completed, 8);
  }, [agents, status]);

  async function runAction(action: "start" | "retry" | "cancel" | "approve") {
    setBusy(true);
    setActionError(null);
    try {
      if (action === "approve") {
        await apiPost(`/api/research/${researchId}/approve`, {
          gate: pendingGate || undefined,
          note: note.trim() || undefined,
        });
        setNote("");
      } else {
        await apiPost(`/api/research/${researchId}/${action}`);
      }
      await load();
      setStatus((current) => (current === "awaiting_approval" || action === "retry" ? "running" : current));
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(false);
    }
  }

  const running = status === "running" || status === "queued";
  const quality = (project?.quality_json as { overall?: { score?: number; level?: string } } | null)?.overall;

  return (
    <AppShell>
      <div className="animate-fade-in space-y-5">
        {error && <ErrorNote message={error} />}
        {!project && !error && <Spinner label="Loading research workspace" />}

        {project && (
          <>
            <header className="flex flex-wrap items-start justify-between gap-4">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={status} />
                  {pendingGate && <StatusBadge status="pending" />}
                  {project.research_domain && (
                    <span className="rounded-full border border-white/10 px-2.5 py-1 text-[10px] uppercase tracking-wide text-slate-400">
                      {project.research_domain}
                    </span>
                  )}
                  {project.revision_count > 0 && (
                    <span className="rounded-full border border-amber-400/30 bg-amber-400/10 px-2.5 py-1 text-[10px] text-amber-300">
                      {project.revision_count} revision cycle{project.revision_count > 1 ? "s" : ""}
                    </span>
                  )}
                </div>
                <h1 className="mt-2 text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl">
                  {project.research_title}
                </h1>
                <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-400">{project.research_question}</p>
                <p className="mt-1.5 text-[11px] text-slate-500">
                  Stage {stageIndex} of 8 · updated {formatDate(project.updated_at)} ·{" "}
                  {String((project.model_info as { mode?: string } | null)?.mode || "deterministic-rules")}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {(status === "draft" || status === "cancelled") && (
                  <button onClick={() => runAction("start")} disabled={busy} className={buttonPrimary}>
                    <Play size={15} /> Start run
                  </button>
                )}
                {status === "failed" && (
                  <button onClick={() => runAction("retry")} disabled={busy} className={buttonPrimary}>
                    <RefreshCw size={15} /> Retry from checkpoint
                  </button>
                )}
                {running && (
                  <button onClick={() => runAction("cancel")} disabled={busy} className={buttonDanger}>
                    <XCircle size={15} /> Cancel
                  </button>
                )}
                <Link href={`/research/${researchId}/results`} className={buttonSecondary}>
                  <BarChart3 size={15} /> Results
                </Link>
                {project.has_report && (
                  <Link href={`/research/${researchId}/report`} className={buttonSecondary}>
                    <FileText size={15} /> Report
                  </Link>
                )}
              </div>
            </header>

            {project.error_message && (
              <div className="flex items-start gap-2 rounded-xl border border-rose-500/20 bg-rose-500/[0.06] px-4 py-3 text-xs text-rose-200">
                <AlertTriangle size={15} className="mt-0.5 shrink-0" />
                <div>
                  <p className="font-medium">Workflow error</p>
                  <p className="mt-0.5 leading-relaxed text-rose-200/80">{project.error_message}</p>
                  <p className="mt-1 text-[11px] text-rose-200/60">
                    Completed agent output is preserved. Retrying resumes from the failed stage.
                  </p>
                </div>
              </div>
            )}

            {status === "awaiting_approval" && pendingGate && (
              <div className="rounded-2xl border border-amber-400/25 bg-amber-400/[0.06] p-4">
                <div className="flex items-start gap-2">
                  <PauseCircle size={16} className="mt-0.5 text-amber-300" />
                  <div className="flex-1">
                    <p className="text-sm font-medium text-amber-200">
                      Human review required — {GATE_LABELS[pendingGate] || pendingGate}
                    </p>
                    <p className="mt-1 text-[11px] leading-relaxed text-amber-100/70">
                      The workflow is paused at a checkpoint. Review the agent output below, then approve to resume the
                      remaining agents.
                    </p>
                    <div className="mt-3 flex flex-col gap-2 sm:flex-row">
                      <input
                        className={`${inputClass} sm:max-w-md`}
                        placeholder="Reviewer note (optional)"
                        value={note}
                        onChange={(event) => setNote(event.target.value)}
                      />
                      <button onClick={() => runAction("approve")} disabled={busy} className={buttonPrimary}>
                        {busy ? <Loader2 size={15} className="animate-spin" /> : <CheckCircle2 size={15} />}
                        Approve &amp; resume
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {actionError && <ErrorNote message={actionError} />}

            <Panel
              title="Agent pipeline"
              subtitle="Execution status is reported by the backend; no progress values are simulated."
              action={
                <span className="text-[11px] text-slate-500">
                  {agents.filter((agent) => agent.execution_status === "completed").length}/8 complete
                </span>
              }
            >
              <Pipeline agents={agents} revisionCount={project.revision_count} />
              <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {agents.map((agent) => (
                  <AgentCard
                    key={agent.id}
                    agent={agent}
                    onInspect={setInspect}
                    highlight={agent.execution_status === "running"}
                  />
                ))}
              </div>
            </Panel>

            <div className="grid gap-4 lg:grid-cols-[1.1fr_0.9fr]">
              <Panel title="Run summary" subtitle="Everything stored for reproducibility.">
                <KeyValue label="Status" value={<StatusBadge status={status} />} />
                <KeyValue label="Approval" value={<span className="capitalize">{project.approval_status.replace(/_/g, " ")}</span>} />
                <KeyValue label="Revision cycles" value={project.revision_count} />
                <KeyValue label="Datasets" value={project.datasets.length} />
                <KeyValue label="Papers retrieved" value={project.papers.length} />
                <KeyValue label="Experiments recorded" value={project.experiments.length} />
                <KeyValue label="Quality rubric" value={quality?.score != null ? `${quality.score}/100 (${quality.level})` : "pending"} />
                <KeyValue label="Created" value={formatDate(project.created_at)} />
                <KeyValue label="Completed" value={formatDate(project.completed_at)} />
                <div className="mt-3">
                  <p className="text-[10px] uppercase tracking-wide text-slate-500">Approval trail</p>
                  <ul className="mt-2 space-y-2">
                    {(project.approvals || []).length === 0 && <li className="text-[11px] text-slate-500">No gates recorded yet.</li>}
                    {project.approvals.map((approval) => (
                      <li key={approval.id} className="flex items-center justify-between gap-2 rounded-lg border border-white/[0.05] px-2.5 py-2">
                        <span className="text-[11px] text-slate-300">{GATE_LABELS[approval.gate] || approval.gate}</span>
                        <StatusBadge status={approval.status} />
                      </li>
                    ))}
                  </ul>
                </div>
              </Panel>

              <Panel
                title="Results snapshot"
                subtitle="Read the aggregated evidence produced so far."
                action={
                  <Link href={`/research/${researchId}/results`} className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-100">
                    Full results <ArrowRight size={12} />
                  </Link>
                }
              >
                {results ? (
                  <div className="space-y-3">
                    <div className="rounded-xl border border-white/[0.06] bg-ink-900/40 p-3">
                      <p className="text-[10px] uppercase tracking-wide text-slate-500">Evidence status</p>
                      <p className="mt-1 text-xs capitalize text-slate-200">
                        {String(results.experiment.conclusion || "pending").replace(/_/g, " ")}
                      </p>
                    </div>
                    <div className="rounded-xl border border-white/[0.06] bg-ink-900/40 p-3">
                      <p className="text-[10px] uppercase tracking-wide text-slate-500">Critic decision</p>
                      <p className="mt-1 text-xs capitalize text-slate-200">
                        {String(results.critic.decision || "pending").replace(/_/g, " ")}
                      </p>
                      {results.critic.approval_status && (
                        <p className="mt-1 text-[10px] text-slate-500">{String(results.critic.approval_status).replace(/_/g, " ")}</p>
                      )}
                    </div>
                    <div className="rounded-xl border border-white/[0.06] bg-ink-900/40 p-3">
                      <p className="text-[10px] uppercase tracking-wide text-slate-500">Statistical tests</p>
                      <p className="mt-1 text-xs text-slate-200">
                        {(results.experiment.tests?.length as number) || 0} executed ·{" "}
                        {(results.literature.papers?.length as number) || 0} papers
                      </p>
                    </div>
                    {results.errors.length > 0 && (
                      <div className="rounded-xl border border-amber-400/20 bg-amber-400/[0.05] p-3">
                        <p className="text-[10px] uppercase tracking-wide text-amber-300">Warnings</p>
                        <p className="mt-1 text-[11px] text-amber-100/80">{results.errors.length} issue(s) recorded</p>
                      </div>
                    )}
                  </div>
                ) : (
                  <EmptyState title="No results yet" description="Results appear as agents complete their stages." icon={<BarChart3 size={22} />} />
                )}
              </Panel>
            </div>

            <Panel
              title="Execution log"
              subtitle="Backend event trail with agent attribution."
              action={
                <Link href="/history" className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-100">
                  <History size={12} /> History
                </Link>
              }
            >
              <div className="space-y-2">
                {agents.every((agent) => agent.execution_status === "waiting") && (
                  <p className="text-xs text-slate-500">The run has not started yet.</p>
                )}
                {agents
                  .filter((agent) => agent.summary || agent.error_message)
                  .map((agent) => (
                    <div key={agent.id} className="flex items-start gap-3 rounded-lg border border-white/[0.05] bg-ink-900/40 px-3 py-2">
                      <span className="mt-0.5 text-[10px] uppercase tracking-wide text-slate-600">{agent.agent_name.replace(/_/g, " ")}</span>
                      <p className={`flex-1 text-[11px] leading-relaxed ${agent.error_message ? "text-rose-300" : "text-slate-300"}`}>
                        {agent.error_message || agent.summary}
                      </p>
                      <span className="text-[10px] text-slate-600">{formatDate(agent.completed_at || agent.started_at)}</span>
                    </div>
                  ))}
              </div>
            </Panel>
          </>
        )}
      </div>

      {inspect && Number.isFinite(researchId) && (
        <AgentDrawer researchId={researchId} agentName={inspect} onClose={() => setInspect(null)} />
      )}
    </AppShell>
  );
}
