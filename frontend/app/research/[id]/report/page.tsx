"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Download, FileText, Loader2, Printer } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { MarkdownReport, reportHeadings } from "@/components/MarkdownReport";
import { buttonPrimary, buttonSecondary, ErrorNote, Panel, Spinner } from "@/components/ui";
import { apiGet, downloadReport, formatDate } from "@/lib/api";
import type { Report } from "@/lib/types";

export default function ReportPage() {
  const params = useParams<{ id: string }>();
  const researchId = Number(params?.id);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    if (!Number.isFinite(researchId)) return;
    apiGet<Report>(`/api/research/${researchId}/report`)
      .then(setReport)
      .catch((err: Error) => setError(err.message));
  }, [researchId]);

  const headings = useMemo(() => (report ? reportHeadings(report.report_content) : []), [report]);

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
      <div className="animate-fade-in space-y-5">
        <header className="flex flex-wrap items-center justify-between gap-3">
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
            {report && <p className="mt-1 text-[11px] text-slate-500">Generated {formatDate(report.generated_at)} · identical content in PDF and Markdown</p>}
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
          <div className="grid gap-5 lg:grid-cols-[220px_minmax(0,1fr)]">
            <aside className="hidden lg:block">
              <div className="sticky top-6 rounded-2xl border border-white/[0.06] bg-ink-800/60 p-4">
                <p className="text-[10px] uppercase tracking-[0.18em] text-slate-500">Contents</p>
                <nav className="mt-3 space-y-1">
                  {headings.map((heading) => (
                    <a
                      key={heading.id}
                      href={`#${heading.id}`}
                      className="block truncate rounded-md px-2 py-1.5 text-[11px] text-slate-400 transition hover:bg-white/5 hover:text-slate-100"
                      title={heading.text}
                    >
                      {heading.text}
                    </a>
                  ))}
                </nav>
                <p className="mt-4 border-t border-white/[0.06] pt-3 text-[10px] leading-relaxed text-slate-600">
                  Citations resolve to live bibliographic records. Statistical results are computed from stored data.
                </p>
              </div>
            </aside>

            <Panel className="min-w-0">
              <div className="min-w-0 pr-1">
                <MarkdownReport markdown={report.report_content} researchId={researchId} />
              </div>
            </Panel>
          </div>
        )}
      </div>
    </AppShell>
  );
}
