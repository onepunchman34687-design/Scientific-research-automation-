"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ArrowRight, FileSpreadsheet, FlaskConical, Loader2, UploadCloud, X } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { EngineBadge } from "@/components/EngineBadge";
import { buttonPrimary, buttonSecondary, ErrorNote, inputClass, Panel } from "@/components/ui";
import { apiPost, apiUpload, formatBytes } from "@/lib/api";
import type { DatasetMeta, ProjectDetail } from "@/lib/types";

const DOMAINS = [
  "General Science",
  "Biomedical Science",
  "Neuroscience",
  "Psychology",
  "Epidemiology & Public Health",
  "Environmental Science",
  "Economics & Finance",
  "Social Science",
  "Computer Science & AI",
  "Physics & Astronomy",
  "Chemistry & Materials",
];

export default function NewResearchPage() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [question, setQuestion] = useState("");
  const [domain, setDomain] = useState("General Science");
  const [instructions, setInstructions] = useState("");
  const [autoApprove, setAutoApprove] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [stage, setStage] = useState<string | null>(null);

  function addFiles(selected: FileList | null) {
    if (!selected) return;
    const next = Array.from(selected).filter((file) =>
      /\.(csv|xlsx|json)$/i.test(file.name),
    );
    if (next.length !== Array.from(selected).length) {
      setError("Only CSV, XLSX and JSON datasets are accepted.");
    }
    setFiles((current) => [...current, ...next].slice(0, 3));
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (question.trim().length < 10) {
      setError("Please describe the research question in at least 10 characters.");
      return;
    }
    try {
      setStage("Creating research project");
      const project = await apiPost<ProjectDetail>("/api/research", {
        research_title: title.trim() || null,
        research_question: question.trim(),
        research_domain: domain,
        instructions: instructions.trim() || null,
        auto_approve: autoApprove,
      });

      for (const [index, file] of files.entries()) {
        setStage(`Uploading dataset ${index + 1} of ${files.length}`);
        await apiUpload<DatasetMeta>(`/api/research/${project.id}/upload`, file);
      }

      setStage("Starting the seven-agent workflow");
      await apiPost(`/api/research/${project.id}/start`);
      router.push(`/research/${project.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start the research");
      setStage(null);
    }
  }

  const busy = stage !== null;

  return (
    <AppShell>
      <div className="animate-fade-in mx-auto max-w-3xl space-y-6">
        <header>
          <p className="text-[10px] uppercase tracking-[0.24em] text-slate-500">New investigation</p>
          <h1 className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-50">Start a research run</h1>
          <p className="mt-1 max-w-xl text-xs leading-relaxed text-slate-400">
            Provide a question and optionally a dataset. The pipeline plans the study, retrieves live literature,
            profiles the data, states a falsifiable hypothesis, runs statistics, asks an independent critic to review
            the work, then writes a traceable report.
          </p>
          <div className="mt-3">
            <EngineBadge />
          </div>
        </header>

        <form onSubmit={submit} className="space-y-4">
          <Panel title="Research question" subtitle="Be specific: population, variables and outcome.">
            <div className="space-y-4">
              <div>
                <label className="mb-1.5 block text-[11px] font-medium uppercase tracking-wide text-slate-500">
                  Title (optional)
                </label>
                <input
                  className={inputClass}
                  placeholder="e.g. Study time and examination performance in secondary education"
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  maxLength={500}
                  disabled={busy}
                />
              </div>
              <div>
                <label className="mb-1.5 block text-[11px] font-medium uppercase tracking-wide text-slate-500">
                  Research question *
                </label>
                <textarea
                  className={`${inputClass} min-h-[120px] resize-y`}
                  placeholder="e.g. Does study time predict exam scores among secondary students, after accounting for prior attainment and sleep duration?"
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  maxLength={5000}
                  required
                  disabled={busy}
                />
                <p className="mt-1 text-right text-[10px] text-slate-600">{question.length}/5000</p>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1.5 block text-[11px] font-medium uppercase tracking-wide text-slate-500">
                    Research domain
                  </label>
                  <select
                    className={inputClass}
                    value={domain}
                    onChange={(event) => setDomain(event.target.value)}
                    disabled={busy}
                  >
                    {DOMAINS.map((item) => (
                      <option key={item} value={item} className="bg-ink-900">
                        {item}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="flex items-end">
                  <label className="flex w-full cursor-pointer items-start gap-3 rounded-xl border border-white/[0.07] bg-ink-900/50 p-3">
                    <input
                      type="checkbox"
                      checked={autoApprove}
                      onChange={(event) => setAutoApprove(event.target.checked)}
                      className="mt-0.5 h-4 w-4 accent-[#6d8bff]"
                      disabled={busy}
                    />
                    <span>
                      <span className="block text-xs font-medium text-slate-200">Skip human approval gates</span>
                      <span className="mt-0.5 block text-[10px] leading-relaxed text-slate-500">
                        Run plan and hypothesis gates automatically. The critic still reviews the science.
                      </span>
                    </span>
                  </label>
                </div>
              </div>
              <div>
                <label className="mb-1.5 block text-[11px] font-medium uppercase tracking-wide text-slate-500">
                  Additional instructions (optional)
                </label>
                <textarea
                  className={`${inputClass} min-h-[80px] resize-y`}
                  placeholder="Constraints, variables of interest, or context the agents should respect."
                  value={instructions}
                  onChange={(event) => setInstructions(event.target.value)}
                  maxLength={5000}
                  disabled={busy}
                />
              </div>
            </div>
          </Panel>

          <Panel
            title="Dataset"
            subtitle="CSV, XLSX or JSON · up to 15 MiB each · originals are stored untouched and cleaned copies are separate."
          >
            <div
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => {
                event.preventDefault();
                addFiles(event.dataTransfer.files);
              }}
              className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-white/12 bg-ink-900/40 px-6 py-8 text-center"
            >
              <UploadCloud size={22} className="text-slate-500" />
              <p className="text-xs text-slate-300">Drop datasets here, or</p>
              <button
                type="button"
                onClick={() => inputRef.current?.click()}
                className={buttonSecondary}
                disabled={busy}
              >
                Browse files
              </button>
              <input
                ref={inputRef}
                type="file"
                accept=".csv,.xlsx,.json"
                multiple
                className="hidden"
                onChange={(event) => addFiles(event.target.files)}
              />
            </div>
            {files.length > 0 && (
              <ul className="mt-3 space-y-2">
                {files.map((file, index) => (
                  <li
                    key={`${file.name}-${index}`}
                    className="flex items-center justify-between gap-3 rounded-xl border border-white/[0.06] bg-ink-900/50 px-3 py-2"
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <FileSpreadsheet size={14} className="shrink-0 text-mint" />
                      <div className="min-w-0">
                        <p className="truncate text-xs text-slate-200">{file.name}</p>
                        <p className="text-[10px] text-slate-500">{formatBytes(file.size)}</p>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => setFiles((current) => current.filter((_, itemIndex) => itemIndex !== index))}
                      className="rounded-md p-1 text-slate-500 hover:text-rose-300"
                      aria-label={`Remove ${file.name}`}
                      disabled={busy}
                    >
                      <X size={14} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-3 text-[10px] leading-relaxed text-slate-600">
              No dataset? The run becomes a literature-based synthesis and the report will state that no empirical test
              was possible.
            </p>
          </Panel>

          {error && <ErrorNote message={error} />}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[11px] text-slate-500">
              {busy ? (
                <span className="inline-flex items-center gap-2">
                  <Loader2 size={13} className="animate-spin" /> {stage}…
                </span>
              ) : (
                <>Long runs execute in the background; you can watch every agent live.</>
              )}
            </p>
            <button type="submit" className={buttonPrimary} disabled={busy}>
              {busy ? <Loader2 size={16} className="animate-spin" /> : <FlaskConical size={16} />}
              {busy ? "Starting" : "Start research"}
              {!busy && <ArrowRight size={15} />}
            </button>
          </div>
        </form>
      </div>
    </AppShell>
  );
}
