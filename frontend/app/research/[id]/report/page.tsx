"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Download, FileText, Loader2, Printer, Search, X } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { MarkdownReport, reportHeadings, searchReport } from "@/components/MarkdownReport";
import type { ReportMatch } from "@/components/MarkdownReport";
import { buttonPrimary, buttonSecondary, ErrorNote, Panel, Spinner } from "@/components/ui";
import { apiGet, downloadReport, formatDate } from "@/lib/api";
import type { Report } from "@/lib/types";

function jumpTo(anchor: string) {
  const target = document.getElementById(anchor);
  if (!target) return;
  target.closest("details")?.setAttribute("open", "");
  target.scrollIntoView({ behavior: "smooth", block: "start" });
}

function Contents({
  headings,
  active,
  query,
  setQuery,
  matches,
}: {
  headings: { text: string; id: string; level: number }[];
  active: string;
  query: string;
  setQuery: (value: string) => void;
  matches: ReportMatch[];
}) {
  return (
    <div className="space-y-4">
      <div>
        <label className="relative block">
          <Search size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search this report"
            aria-label="Search this report"
            className="w-full rounded-lg border border-white/10 bg-ink-900/70 py-2 pl-8 pr-8 text-[11.5px] text-slate-200 placeholder:text-slate-600 outline-none transition focus:border-accent/50 focus:ring-2 focus:ring-accent/15"
          />
          {query && (
            <button
              type="button"
              aria-label="Clear search"
              onClick={() => setQuery("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-200"
            >
              <X size={12} />
            </button>
          )}
        </label>
        {query.trim().length >= 2 && (
          <div className="mt-2 space-y-1">
            {matches.length === 0 && <p className="px-1 text-[11px] text-slate-500">No matches.</p>}
            {matches.map((match, index) => (
              <button
                key={`${match.anchor}-${index}`}
                type="button"
                onClick={() => jumpTo(match.anchor)}
                className="block w-full rounded-md px-2 py-1.5 text-left transition hover:bg-white/5"
              >
                <span className="block truncate text-[11px] font-medium text-slate-300">{match.heading}</span>
                <span className="mt-0.5 block text-[10.5px] leading-snug text-slate-500">{match.snippet}</span>
              </button>
            ))}
          </div>
        )}
      </div>
      <div>
        <p className="text-[10px] uppercase tracking-[0.18em] text-slate-500">Contents</p>
        <nav className="mt-2 max-h-[calc(100vh-16rem)] space-y-0.5 overflow-y-auto pr-1">
          {headings.map((heading) => (
            <a
              key={heading.id}
              href={`#${heading.id}`}
              onClick={(event) => {
                event.preventDefault();
                jumpTo(heading.id);
              }}
              className={`block truncate rounded-md py-1.5 text-[11px] transition ${
                heading.level === 0 ? "px-2 font-medium" : "pl-5 pr-2"
              } ${
                active === heading.id
                  ? "bg-accent/10 text-accent-soft"
                  : "text-slate-400 hover:bg-white/5 hover:text-slate-100"
              }`}
              title={heading.text}
            >
              {heading.text}
            </a>
          ))}
        </nav>
      </div>
      <p className="border-t border-white/[0.06] pt-3 text-[10px] leading-relaxed text-slate-600">
        Citations resolve to live bibliographic records. Statistical results are computed from stored data.
      </p>
    </div>
  );
}

export default function ReportPage() {
  const params = useParams<{ id: string }>();
  const researchId = Number(params?.id);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState("");

  useEffect(() => {
    if (!Number.isFinite(researchId)) return;
    apiGet<Report>(`/api/research/${researchId}/report`)
      .then(setReport)
      .catch((err: Error) => setError(err.message));
  }, [researchId]);

  const headings = useMemo(() => (report ? reportHeadings(report.report_content) : []), [report]);
  const matches = useMemo(
    () => (report && query.trim().length >= 2 ? searchReport(report.report_content, query) : []),
    [report, query],
  );

  useEffect(() => {
    if (!headings.length) return;
    const elements = headings
      .map((heading) => document.getElementById(heading.id))
      .filter((element): element is HTMLElement => Boolean(element));
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((left, right) => left.boundingClientRect.top - right.boundingClientRect.top);
        if (visible[0]) setActive(visible[0].target.id);
      },
      { rootMargin: "-15% 0px -70% 0px", threshold: [0, 1] },
    );
    elements.forEach((element) => observer.observe(element));
    return () => {
      elements.forEach((element) => observer.unobserve(element));
      observer.disconnect();
    };
  }, [headings]);

  async function download(format: "pdf" | "markdown") {
    setBusy(format);
    try {
      await downloadReport(researchId, format);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <AppShell>
      <div className="report-page animate-fade-in space-y-5">
        <header className="flex flex-wrap items-center justify-between gap-3 print:hidden">
          <div>
            <Link
              href={`/research/${researchId}`}
              className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-100"
            >
              <ArrowLeft size={12} /> Back to workspace
            </Link>
            <h1 className="mt-2 flex items-center gap-2 text-2xl font-semibold tracking-tight text-slate-50">
              <FileText size={20} className="text-accent-soft" /> Research report
            </h1>
            {report && (
              <p className="mt-1 text-[11px] text-slate-500">
                Generated {formatDate(report.generated_at)} · identical information architecture in PDF and Markdown
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a href={`/research/${researchId}/results`} className={buttonSecondary}>
              Results
            </a>
            <button onClick={() => window.print()} className={buttonSecondary}>
              <Printer size={15} /> Print
            </button>
            <button onClick={() => download("markdown")} disabled={busy !== null} className={buttonSecondary}>
              {busy === "markdown" ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} Markdown
            </button>
            <button onClick={() => download("pdf")} disabled={busy !== null} className={buttonPrimary}>
              {busy === "pdf" ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} PDF
            </button>
          </div>
        </header>

        {error && <ErrorNote message={error} />}
        {!report && !error && <Spinner label="Loading report" />}

        {report && (
          <>
            <details className="rounded-xl border border-white/[0.06] bg-ink-800/60 px-4 py-3 lg:hidden print:hidden">
              <summary className="cursor-pointer text-[11px] font-medium uppercase tracking-[0.14em] text-slate-400">
                Contents &amp; search
              </summary>
              <div className="pt-3">
                <Contents
                  headings={headings}
                  active={active}
                  query={query}
                  setQuery={setQuery}
                  matches={matches}
                />
              </div>
            </details>

            <div className="grid gap-5 lg:grid-cols-[236px_minmax(0,1fr)]">
              <aside className="hidden lg:block print:hidden">
                <div className="sticky top-6 rounded-2xl border border-white/[0.06] bg-ink-800/60 p-4">
                  <Contents
                    headings={headings}
                    active={active}
                    query={query}
                    setQuery={setQuery}
                    matches={matches}
                  />
                </div>
              </aside>

              <Panel className="min-w-0">
                <div className="report-content min-w-0 pr-1">
                  <MarkdownReport markdown={report.report_content} researchId={researchId} />
                </div>
              </Panel>
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
