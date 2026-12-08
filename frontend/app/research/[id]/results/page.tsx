"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  BarChart3,
  BookOpen,
  Beaker,
  FileText,
  FlaskConical,
  Microscope,
  ShieldCheck,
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
import { AuthImage } from "@/components/MarkdownReport";
import { EmptyState, ErrorNote, Panel, Spinner, StatusBadge } from "@/components/ui";
import { apiGet, formatDate } from "@/lib/api";
import type { Chart, QualityCriterion, Results } from "@/lib/types";

function SectionHeader({ icon, title, subtitle }: { icon: React.ReactNode; title: string; subtitle?: string }) {
  return (
    <div className="flex items-start gap-3">
      <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-white/10 bg-ink-900 text-accent-soft">
        {icon}
      </span>
      <div>
        <h2 className="text-sm font-semibold text-slate-100">{title}</h2>
        {subtitle && <p className="mt-0.5 text-[11px] leading-relaxed text-slate-500">{subtitle}</p>}
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-white/[0.06] bg-ink-900/40 p-3">
      <p className="text-[10px] uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-sm font-medium text-slate-200">{value}</p>
    </div>
  );
}

export default function ResultsPage() {
  const params = useParams<{ id: string }>();
  const researchId = Number(params?.id);
  const [results, setResults] = useState<Results | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!Number.isFinite(researchId)) return;
    apiGet<Results>(`/api/research/${researchId}/results`)
      .then(setResults)
      .catch((err: Error) => setError(err.message));
  }, [researchId]);

  const literature = results?.literature || {};
  const papers: any[] = literature.papers || [];
  const analysis = results?.data_analysis || {};
  const profile = analysis.profile || {};
  const hypothesis = results?.hypothesis || {};
  const primary = hypothesis.primary_hypothesis || {};
  const experiment = results?.experiment || {};
  const critic = results?.critic || {};
  const quality = results?.quality as { overall?: any; criteria?: QualityCriterion[]; disclaimer?: string };
  const tests: any[] = experiment.tests || [];
  const regression = experiment.regression;
  const charts: Chart[] = results?.charts || [];
  const correlationPairs: any[] = profile.correlation_top_pairs || [];
  const correlationData = correlationPairs.slice(0, 8).map((pair) => ({
    name: `${pair.x} ↔ ${pair.y}`,
    value: Math.abs(pair.pearson_r),
    r: pair.pearson_r,
  }));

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
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-slate-50">Research results</h1>
            <p className="mt-1 text-xs text-slate-400">
              Evidence produced by the eight-agent workflow. Every number below is computed from stored data or live
              bibliographic records.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {critic.decision && <StatusBadge status={critic.decision} />}
            <Link
              href={`/research/${researchId}/report`}
              className="inline-flex items-center gap-2 rounded-xl border border-white/10 px-4 py-2.5 text-sm text-slate-200 hover:bg-white/5"
            >
              <FileText size={15} /> Report
            </Link>
          </div>
        </header>

        {error && <ErrorNote message={error} />}
        {!results && !error && <Spinner label="Loading results" />}

        {results && (
          <>
            {results.errors.length > 0 && (
              <div className="rounded-xl border border-amber-400/20 bg-amber-400/[0.05] px-4 py-3">
                <p className="flex items-center gap-2 text-xs font-medium text-amber-200">
                  <AlertTriangle size={14} /> {results.errors.length} recorded issue(s)
                </p>
                <ul className="mt-2 space-y-1 text-[11px] text-amber-100/70">
                  {results.errors.slice(0, 4).map((issue, index) => (
                    <li key={index}>• {issue.message}</li>
                  ))}
                </ul>
              </div>
            )}

            <Panel>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Stat label="Literature records" value={papers.length} />
                <Stat label="Relevant publications" value={literature.primary_paper_count ?? papers.filter((p: any) => ["highly relevant", "moderately relevant"].includes(p.relevance_tier)).length} />
                <Stat label="Excluded publications" value={literature.excluded_paper_count ?? papers.filter((p: any) => !["highly relevant", "moderately relevant"].includes(p.relevance_tier)).length} />
                <Stat label="Dataset rows" value={profile.record_count ?? "no dataset"} />
                <Stat label="Statistical tests" value={tests.length} />
                <Stat
                  label="Evidence status"
                  value={<span className="capitalize">{String(experiment.conclusion || "pending").replace(/_/g, " ")}</span>}
                />
              </div>
            </Panel>

            {/* Quality rubric */}
            {quality?.criteria && quality.criteria.length > 0 && (
              <Panel
                title={<SectionHeader icon={<ShieldCheck size={15} />} title="Research quality rubric" />}
                subtitle={quality.disclaimer}
              >
                <div className="mb-4 flex flex-wrap items-center gap-3">
                  <span className="text-3xl font-semibold text-slate-100">{quality.overall?.score ?? "—"}</span>
                  <div>
                    <p className="text-[11px] uppercase tracking-wide text-slate-500">Composite (unweighted mean)</p>
                    <p className="text-xs capitalize text-slate-300">{quality.overall?.level}</p>
                  </div>
                </div>
                <div className="space-y-3">
                  {quality.criteria.map((criterion) => (
                    <div key={criterion.key}>
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="font-medium text-slate-200">{criterion.label}</span>
                        <span className="text-slate-400">
                          {criterion.score ?? "n/a"} / 100 · <span className="capitalize">{criterion.level}</span>
                        </span>
                      </div>
                      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                        <div
                          className={`h-full rounded-full ${
                            (criterion.score ?? 0) >= 75
                              ? "bg-mint"
                              : (criterion.score ?? 0) >= 50
                                ? "bg-accent"
                                : "bg-amber-400"
                          }`}
                          style={{ width: `${criterion.score ?? 0}%` }}
                        />
                      </div>
                      <p className="mt-1 text-[10.5px] leading-relaxed text-slate-500">{criterion.explanation}</p>
                    </div>
                  ))}
                </div>
              </Panel>
            )}

            {/* Literature */}
            <Panel
              title={<SectionHeader icon={<BookOpen size={15} />} title="Literature review" subtitle="Live API records with resolvable identifiers." />}
            >
              <p className="text-[12.5px] leading-relaxed text-slate-300">
                {literature.summary || "No literature records were retrieved. The report states this explicitly."}
              </p>
              {(literature.research_gaps || []).length > 0 && (
                <div className="mt-4">
                  <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Research gaps</h3>
                  <ul className="mt-1.5 space-y-1 text-[11.5px] text-slate-400">
                    {(literature.research_gaps as string[]).map((gap, index) => (
                      <li key={index}>• {gap}</li>
                    ))}
                  </ul>
                </div>
              )}
              {(literature.conflicting_findings || []).length > 0 && (
                <div className="mt-4">
                  <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Conflicting findings</h3>
                  <ul className="mt-1.5 space-y-1 text-[11.5px] text-amber-200/80">
                    {(literature.conflicting_findings as string[]).map((conflict, index) => (
                      <li key={index}>• {conflict}</li>
                    ))}
                  </ul>
                </div>
              )}
              {papers.length > 0 ? (
                <div className="mt-4 overflow-x-auto rounded-xl border border-white/[0.06]">
                  <table className="w-full min-w-[640px] text-left text-[11.5px]">
                    <thead className="bg-white/[0.04] text-[10px] uppercase tracking-wide text-slate-400">
                      <tr>
                        <th className="px-3 py-2">Title</th>
                        <th className="px-3 py-2">Authors</th>
                        <th className="px-3 py-2">Year</th>
                        <th className="px-3 py-2">Relevance tier</th>
                        <th className="px-3 py-2">Score</th>
                        <th className="px-3 py-2">Study type</th>
                        <th className="px-3 py-2">Abstract</th>
                        <th className="px-3 py-2">Source</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.04]">
                      {papers.map((paper, index) => (
                        <tr key={paper.id || index} className="hover:bg-white/[0.02]">
                          <td className="px-3 py-2 align-top">
                            {paper.source_url ? (
                              <a
                                href={paper.source_url}
                                target="_blank"
                                rel="noreferrer noopener"
                                className="text-accent-soft hover:underline"
                              >
                                {paper.title}
                              </a>
                            ) : (
                              <span className="text-slate-300">{paper.title}</span>
                            )}
                            {paper.doi && <p className="mt-0.5 font-mono text-[10px] text-slate-500">{paper.doi}</p>}
                          </td>
                          <td className="px-3 py-2 align-top text-slate-400">{paper.authors || "unavailable"}</td>
                          <td className="px-3 py-2 align-top text-slate-400">{paper.publication_year || "n.d."}</td>
                          <td className="px-3 py-2 align-top text-slate-500">{paper.relevance_tier || "unclassified"}</td>
                          <td className="px-3 py-2 align-top text-slate-500">{typeof paper.relevance === "number" ? paper.relevance.toFixed(2) : "n/a"}</td>
                          <td className="px-3 py-2 align-top text-slate-500">{paper.study_type || "unclassified"}</td>
                          <td className="px-3 py-2 align-top text-slate-500">{paper.has_abstract === false ? "missing" : paper.abstract ? "available" : "metadata only"}</td>
                          <td className="px-3 py-2 align-top text-slate-500">{paper.source_api}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <EmptyState
                  title="No publications retrieved"
                  description="No citations were invented. Re-run retrieval later or supply a reference list."
                  icon={<BookOpen size={20} />}
                />
              )}
            </Panel>

            {/* Data analysis */}
            <Panel
              title={<SectionHeader icon={<BarChart3 size={15} />} title="Data analysis" subtitle="Profiling on a cleaned copy; originals preserved." />}
            >
              {profile.record_count ? (
                <div className="space-y-4">
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <Stat label="Records" value={profile.record_count} />
                    <Stat label="Variables" value={profile.column_count} />
                    <Stat label="Completeness" value={`${profile.completeness_pct}%`} />
                    <Stat label="Duplicate rows" value={`${profile.duplicate_pct}%`} />
                  </div>

                  {correlationData.length > 1 && (
                    <div>
                      <h3 className="mb-2 text-[11px] font-medium uppercase tracking-wide text-slate-500">
                        Strongest associations (|Pearson r|)
                      </h3>
                      <div className="h-48 w-full">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={correlationData} layout="vertical" margin={{ left: 12, right: 16, top: 4, bottom: 4 }}>
                            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" horizontal={false} />
                            <XAxis type="number" domain={[0, 1]} tick={{ fill: "#7c8298", fontSize: 10 }} axisLine={false} tickLine={false} />
                            <YAxis
                              type="category"
                              dataKey="name"
                              width={150}
                              tick={{ fill: "#8b90a5", fontSize: 9.5 }}
                              axisLine={false}
                              tickLine={false}
                            />
                            <Tooltip
                              contentStyle={{
                                background: "#111524",
                                border: "1px solid rgba(255,255,255,0.08)",
                                borderRadius: 12,
                                fontSize: 11,
                                color: "#e2e8f0",
                              }}
                              formatter={(value: number) => [value.toFixed(3), "|r|"]}
                            />
                            <Bar dataKey="value" radius={[0, 5, 5, 0]}>
                              {correlationData.map((entry, index) => (
                                <Cell key={index} fill={entry.r >= 0 ? "#6d8bff" : "#39d9b8"} />
                              ))}
                            </Bar>
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    </div>
                  )}

                  {(profile.descriptive_statistics || []).length > 0 && (
                    <div className="overflow-x-auto rounded-xl border border-white/[0.06]">
                      <table className="w-full min-w-[620px] text-left text-[11.5px]">
                        <thead className="bg-white/[0.04] text-[10px] uppercase tracking-wide text-slate-400">
                          <tr>
                            <th className="px-3 py-2">Variable</th>
                            <th className="px-3 py-2">n</th>
                            <th className="px-3 py-2">Mean</th>
                            <th className="px-3 py-2">SD</th>
                            <th className="px-3 py-2">Min</th>
                            <th className="px-3 py-2">Median</th>
                            <th className="px-3 py-2">Max</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/[0.04]">
                          {(profile.descriptive_statistics as any[]).map((row) => (
                            <tr key={row.column}>
                              <td className="px-3 py-2 text-slate-200">{row.column}</td>
                              <td className="px-3 py-2 text-slate-400">{row.count}</td>
                              <td className="px-3 py-2 text-slate-400">{row.mean}</td>
                              <td className="px-3 py-2 text-slate-400">{row.std}</td>
                              <td className="px-3 py-2 text-slate-400">{row.min}</td>
                              <td className="px-3 py-2 text-slate-400">{row.median}</td>
                              <td className="px-3 py-2 text-slate-400">{row.max}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {(analysis.datasets?.[0]?.cleaning?.actions || []).length > 0 && (
                    <div>
                      <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Cleaning actions</h3>
                      <ul className="mt-1.5 space-y-1 text-[11px] text-slate-400">
                        {analysis.datasets[0].cleaning.actions.map((action: any, index: number) => (
                          <li key={index}>
                            • {String(action.action).replace(/_/g, " ")}
                            {action.column ? ` — ${action.column}` : ""}
                            {action.rows ? ` (${action.rows} rows)` : ""}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              ) : (
                <EmptyState
                  title="No dataset analysed"
                  description="This run is literature-only. Upload a dataset and re-run to enable statistical testing."
                  icon={<BarChart3 size={20} />}
                />
              )}
            </Panel>

            {/* Hypothesis */}
            <Panel
              title={<SectionHeader icon={<Microscope size={15} />} title="Hypothesis" subtitle="AI-generated proposals, not established findings." />}
            >
              {primary.statement ? (
                <div className="space-y-3">
                  <div className="rounded-xl border border-accent/20 bg-accent/[0.05] p-3">
                    <p className="text-[10px] uppercase tracking-wide text-accent-soft">H1 · Primary hypothesis</p>
                    <p className="mt-1 text-[12.5px] leading-relaxed text-slate-200">{primary.statement}</p>
                  </div>
                  <div className="grid gap-3 md:grid-cols-2">
                    <div className="rounded-xl border border-white/[0.06] bg-ink-900/40 p-3">
                      <p className="text-[10px] uppercase tracking-wide text-slate-500">Null hypothesis</p>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-slate-300">{primary.null_hypothesis}</p>
                    </div>
                    <div className="rounded-xl border border-white/[0.06] bg-ink-900/40 p-3">
                      <p className="text-[10px] uppercase tracking-wide text-slate-500">Alternative hypothesis</p>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-slate-300">{primary.alternative_hypothesis}</p>
                    </div>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <Stat label="Outcome variable" value={primary.dependent_variable || "—"} />
                    <Stat label="Predictors" value={(primary.independent_variables || []).join(", ") || "—"} />
                    <Stat label="Suggested test" value={primary.suggested_test || "—"} />
                  </div>
                  <p className="text-[11px] leading-relaxed text-slate-500">{hypothesis.caveat}</p>
                </div>
              ) : (
                <EmptyState title="No hypothesis generated" icon={<Microscope size={20} />} />
              )}
            </Panel>

            {/* Experiment */}
            <Panel
              title={<SectionHeader icon={<FlaskConical size={15} />} title="Experimental results" subtitle="Assumption-aware tests with effect sizes and intervals." />}
            >
              {tests.length > 0 ? (
                <div className="space-y-4">
                  <p className="text-[12.5px] leading-relaxed text-slate-300">{experiment.summary}</p>
                  <div className="overflow-x-auto rounded-xl border border-white/[0.06]">
                    <table className="w-full min-w-[720px] text-left text-[11.5px]">
                      <thead className="bg-white/[0.04] text-[10px] uppercase tracking-wide text-slate-400">
                        <tr>
                          <th className="px-3 py-2">Test</th>
                          <th className="px-3 py-2">n</th>
                          <th className="px-3 py-2">Statistic</th>
                          <th className="px-3 py-2">p</th>
                          <th className="px-3 py-2">Effect</th>
                          <th className="px-3 py-2">95% CI</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/[0.04]">
                        {tests.map((test, index) => (
                          <tr key={index} className="hover:bg-white/[0.02]">
                            <td className="px-3 py-2 text-slate-200">
                              {test.method}
                              {test.variables && <span className="ml-1 text-slate-500">({test.variables.join(", ")})</span>}
                            </td>
                            <td className="px-3 py-2 text-slate-400">{test.n}</td>
                            <td className="px-3 py-2 text-slate-400">
                              {test.statistic_name} = {test.test_statistic}
                            </td>
                            <td className={`px-3 py-2 ${test.significant ? "text-mint" : "text-slate-400"}`}>
                              {Number(test.p_value) < 0.001 ? "< 0.001" : Number(test.p_value).toFixed(4)}
                            </td>
                            <td className="px-3 py-2 text-slate-400">
                              {test.effect_size ? `${test.effect_size.name} = ${test.effect_size.value}` : "n/a"}
                            </td>
                            <td className="px-3 py-2 text-slate-500">
                              {Array.isArray(test.confidence_interval) ? `[${test.confidence_interval.join(", ")}]` : "n/a"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {regression?.coefficients?.length > 0 && (
                    <div>
                      <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Regression model</h3>
                      <p className="mt-1 text-[11px] text-slate-400">
                        R² = {regression.r_squared}, adjusted R² = {regression.adjusted_r_squared}, F = {regression.f_statistic},{" "}
                        p = {Number(regression.f_p_value) < 0.001 ? "< 0.001" : Number(regression.f_p_value).toFixed(4)}
                      </p>
                      <div className="mt-2 overflow-x-auto rounded-xl border border-white/[0.06]">
                        <table className="w-full min-w-[520px] text-left text-[11.5px]">
                          <thead className="bg-white/[0.04] text-[10px] uppercase tracking-wide text-slate-400">
                            <tr>
                              <th className="px-3 py-2">Predictor</th>
                              <th className="px-3 py-2">Coefficient</th>
                              <th className="px-3 py-2">p</th>
                              <th className="px-3 py-2">95% CI</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-white/[0.04]">
                            {regression.coefficients.map((coefficient: any) => (
                              <tr key={coefficient.variable}>
                                <td className="px-3 py-2 text-slate-200">{coefficient.variable}</td>
                                <td className="px-3 py-2 text-slate-400">{coefficient.coefficient}</td>
                                <td className="px-3 py-2 text-slate-400">{Number(coefficient.p_value).toFixed(4)}</td>
                                <td className="px-3 py-2 text-slate-500">
                                  [{coefficient.ci_low}, {coefficient.ci_high}]
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                  {charts.length > 0 && (
                    <div className="grid gap-3 md:grid-cols-2">
                      {charts.map((chart) => (
                        <figure key={chart.filename} className="overflow-hidden rounded-xl border border-white/[0.06]">
                          <AuthImage
                            path={`/api/research/${researchId}/charts/${chart.filename}`}
                            alt={chart.alt_text || chart.title}
                            className="w-full bg-white"
                          />
                          <figcaption className="bg-ink-900/60 px-3 py-2 text-[10.5px] leading-relaxed text-slate-500">
                            <span className="font-medium text-slate-300">{chart.title}.</span> {chart.description}
                          </figcaption>
                        </figure>
                      ))}
                    </div>
                  )}

                  {(experiment.limitations || []).length > 0 && (
                    <div>
                      <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Limitations</h3>
                      <ul className="mt-1.5 space-y-1 text-[11px] text-slate-400">
                        {(experiment.limitations as string[]).map((item, index) => (
                          <li key={index}>• {item}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              ) : (
                <EmptyState
                  title="Experiment not executed"
                  description={String(experiment.reason || "No statistical test could be executed with the available evidence. No results are inferred.")}
                  icon={<FlaskConical size={20} />}
                />
              )}
            </Panel>

            {/* Evidence synthesis */}
            {results.evidence_synthesis && (
              <Panel
                title={<SectionHeader icon={<BookOpen size={15} />} title="Evidence synthesis" subtitle="Cross-study comparison of relevant publications." />}
              >
                <div className="space-y-3 text-[12px] text-slate-300">
                  <p>
                    Included studies: {results.evidence_synthesis.included_studies ?? 0} · Certainty:{" "}
                    {results.evidence_synthesis.certainty ?? "unassessed"} · Type:{" "}
                    {results.evidence_synthesis.synthesis_type ?? "narrative"}
                  </p>
                  {(results.evidence_synthesis.consistent_findings || []).length > 0 && (
                    <div>
                      <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Consistent findings</h3>
                      <ul className="mt-1.5 space-y-1 text-[11.5px] text-slate-400">
                        {results.evidence_synthesis.consistent_findings.map((x: string, i: number) => (
                          <li key={i}>• {x}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {(results.evidence_synthesis.conflicting_findings || []).length > 0 && (
                    <div>
                      <h3 className="text-[11px] font-medium uppercase tracking-wide text-amber-300">Conflicting findings</h3>
                      <ul className="mt-1.5 space-y-1 text-[11.5px] text-amber-100/80">
                        {results.evidence_synthesis.conflicting_findings.map((x: string, i: number) => (
                          <li key={i}>• {x}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {(results.evidence_synthesis.evidence_gaps || []).length > 0 && (
                    <div>
                      <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Evidence gaps</h3>
                      <ul className="mt-1.5 space-y-1 text-[11.5px] text-slate-400">
                        {results.evidence_synthesis.evidence_gaps.map((x: string, i: number) => (
                          <li key={i}>• {x}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </Panel>
            )}

            {/* Evidence traceability */}
            <Panel
              title={<SectionHeader icon={<BookOpen size={15} />} title="Evidence traceability" subtitle="Conclusions connected to supporting publications." />}
            >
              {(literature.key_findings || []).length > 0 ? (
                <ul className="space-y-2 text-[11.5px] text-slate-300">
                  {(literature.key_findings as string[]).map((finding, index) => (
                    <li key={index} className="rounded-lg border border-white/[0.05] bg-ink-900/40 px-3 py-2">{finding}</li>
                  ))}
                </ul>
              ) : (
                <EmptyState title="No traceable findings" description="Findings appear once literature is retrieved." icon={<BookOpen size={20} />} />
              )}
              {critic.approval_statuses && (
                <div className="mt-4 grid gap-2 sm:grid-cols-3">
                  {Object.entries(critic.approval_statuses || {}).map(([key, value]) => (
                    <div key={key} className="rounded-lg border border-white/[0.06] bg-ink-900/40 p-2">
                      <p className="text-[10px] uppercase tracking-wide text-slate-500">{key.replace(/_/g, " ")}</p>
                      <p className="mt-1 text-xs text-slate-200">{String(value)}</p>
                    </div>
                  ))}
                </div>
              )}
              {critic.quality_gates && (
                <div className="mt-4">
                  <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Quality gates</h3>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    {Object.entries(critic.quality_gates).map(([key, value]: [string, any]) => (
                      <div key={key} className="rounded-lg border border-white/[0.06] bg-ink-900/40 p-2">
                        <div className="flex items-center justify-between">
                          <span className="text-[10px] uppercase tracking-wide text-slate-400">{key.replace(/_/g, " ")}</span>
                          <span className="text-[10px] text-slate-500">{value?.score ?? "n/a"}/100</span>
                        </div>
                        <p className="mt-1 text-[10.5px] leading-relaxed text-slate-500">{value?.explanation}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </Panel>

            {/* Critic */}
            <Panel
              title={<SectionHeader icon={<Beaker size={15} />} title="Critic review" subtitle="Independent assessment; approval is rule-based and auditable." />}
            >
              {critic.summary || critic.methodology_evaluation ? (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center gap-3">
                    <StatusBadge status={critic.decision || "pending"} />
                    <span className="text-[11px] text-slate-500">
                      reviewed {formatDate(critic.reviewed_at)} · {critic.reasoning_engine}
                    </span>
                  </div>
                  <div className="grid gap-3 md:grid-cols-3">
                    <div className="rounded-xl border border-white/[0.06] bg-ink-900/40 p-3">
                      <p className="text-[10px] uppercase tracking-wide text-slate-500">Methodology</p>
                      <p className="mt-1 text-[11px] leading-relaxed text-slate-300">{critic.methodology_evaluation}</p>
                    </div>
                    <div className="rounded-xl border border-white/[0.06] bg-ink-900/40 p-3">
                      <p className="text-[10px] uppercase tracking-wide text-slate-500">Evidence quality</p>
                      <p className="mt-1 text-[11px] leading-relaxed text-slate-300">{critic.evidence_quality}</p>
                    </div>
                    <div className="rounded-xl border border-white/[0.06] bg-ink-900/40 p-3">
                      <p className="text-[10px] uppercase tracking-wide text-slate-500">Statistical reliability</p>
                      <p className="mt-1 text-[11px] leading-relaxed text-slate-300">{critic.statistical_reliability}</p>
                    </div>
                  </div>

                  {(critic.blocking_issues || []).length > 0 && (
                    <div>
                      <h3 className="text-[11px] font-medium uppercase tracking-wide text-amber-300">Blocking issues</h3>
                      <ul className="mt-1.5 space-y-1 text-[11.5px] text-amber-100/80">
                        {critic.blocking_issues.map((issue: any, index: number) => (
                          <li key={index}>• {issue.issue}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {(critic.unsupported_claims || []).length > 0 && (
                    <div>
                      <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Unsupported claims</h3>
                      <ul className="mt-1.5 space-y-1 text-[11.5px] text-slate-400">
                        {critic.unsupported_claims.map((claim: string, index: number) => (
                          <li key={index}>• {claim}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {(critic.improvements || []).length > 0 && (
                    <div>
                      <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Suggested improvements</h3>
                      <ul className="mt-1.5 space-y-1 text-[11.5px] text-slate-400">
                        {critic.improvements.map((item: string, index: number) => (
                          <li key={index}>• {item}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              ) : (
                <EmptyState title="Critic review pending" icon={<Beaker size={20} />} />
              )}
            </Panel>
          </>
        )}
      </div>
    </AppShell>
  );
}
