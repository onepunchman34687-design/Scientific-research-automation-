"""Scientific report assembly: Markdown source of truth plus PDF export."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .storage import report_dir


def _year(value: Any) -> str:
    return str(value) if value else "n.d."


def _link(text: str, url: str | None) -> str:
    if not url:
        return text
    return f"[{text}]({url})"


def _esc(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def table(headers: list[str], rows: list[list[Any]]) -> str:
    if not rows:
        return "_No records available._\n"
    lines = ["| " + " | ".join(_esc(h) for h in headers) + " |"]
    lines.append("|" + "|".join(["---"] * len(headers)) + "|")
    for row in rows:
        lines.append("| " + " | ".join(_esc(str(cell)) for cell in row) + " |")
    return "\n".join(lines) + "\n"


def _fmt_p(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if number < 0.001:
        return "< 0.001"
    return f"{number:.4f}"


def _fmt_ci(ci: Any) -> str:
    if not ci or not isinstance(ci, (list, tuple)) or len(ci) != 2:
        return "n/a"
    return f"[{ci[0]}, {ci[1]}]"


def build_markdown(state: dict[str, Any], meta: dict[str, Any]) -> str:
    plan = state.get("research_plan") or {}
    literature = state.get("literature_results") or {}
    analysis = state.get("data_analysis_results") or {}
    hypothesis = state.get("hypothesis_results") or {}
    experiment = state.get("experiment_results") or {}
    critic = state.get("critic_feedback") or {}
    quality = state.get("quality_assessment") or {}
    papers = literature.get("papers") or []
    profile = analysis.get("profile") or {}
    datasets = analysis.get("datasets") or []
    charts = experiment.get("charts") or []

    title = plan.get("research_title") or state.get("research_title") or "Untitled research"
    generated = datetime.now(timezone.utc)
    engine = meta.get("engine") or state.get("engine") or "deterministic-rules"
    approval = (critic.get("decision") or state.get("approval_status") or "pending").replace("_", " ")

    ref_for = {p.get("id") or p.get("title"): index + 1 for index, p in enumerate(papers)}

    def cite(paper: dict[str, Any]) -> str:
        number = ref_for.get(paper.get("id") or paper.get("title"))
        return f"[{number}]" if number else ""

    out: list[str] = []
    out.append(f"# {title}\n")
    out.append(
        f"**Research question:** {state.get('research_question', '')}\n\n"
        f"**Research ID:** {state.get('research_id')}  \n"
        f"**Generated (UTC):** {generated.isoformat(timespec='seconds')}  \n"
        f"**Reasoning engine:** {engine}  \n"
        f"**Critic decision:** {approval}  \n"
        f"**Revision cycles:** {state.get('revision_count', 0)}\n"
    )
    out.append(
        "> **Scientific integrity notice.** Statistics and citations in this report are produced by "
        "deterministic code against real data and live bibliographic APIs. Narrative interpretation "
        "produced by a language model is labelled with the reasoning engine. Associations reported "
        "here are not evidence of causation, and AI-generated hypotheses are not established findings.\n"
    )

    with_abstract = sum(1 for p in papers if p.get("abstract"))
    abstract_note = (
        f"{with_abstract} of {len(papers)} records expose an abstract."
        if with_abstract == len(papers)
        else f"{with_abstract} of {len(papers)} records expose an abstract; the remainder are cited at metadata level only."
    )

    # 1 Research title
    out.append("## 1. Research Title\n")
    out.append(f"**{title}**\n")
    out.append(f"Research question: *{state.get('research_question', '')}*\n")

    # 2 Abstract
    strength = (experiment.get("conclusion") or "inconclusive").replace("_", " ")
    dataset_line = (
        f"{profile.get('record_count', 0)} records across {profile.get('column_count', 0)} variables"
        if profile
        else "no dataset was analysed"
    )
    out.append("## 2. Abstract\n")
    out.append(
        f"This report documents an automated investigation of the question: *{state.get('research_question', '')}*. "
        f"The workflow retrieved {len(papers)} bibliographic records from live academic indexes "
        f"({', '.join(literature.get('sources_available') or []) or 'no source available'}), "
        f"profiled the available data ({dataset_line}), generated "
        f"{len(hypothesis.get('hypotheses') or [])} testable hypothesis/hypotheses, and executed "
        f"{len(experiment.get('tests') or [])} statistical test(s). "
        f"Evidence status: **{strength}**. "
        f"{(critic.get('methodology_evaluation') or critic.get('summary') or '').strip()} "
        f"The overall rubric level is {quality.get('overall', {}).get('level', 'unavailable')}, which reflects "
        f"evidence completeness rather than scientific validity.\n"
    )

    # 3 Introduction
    out.append("## 3. Introduction\n")
    out.append(
        plan.get("background")
        or (
            f"The question *{state.get('research_question', '')}* addresses the domain "
            f"**{state.get('research_domain') or plan.get('domain') or 'unspecified'}**. "
            "This automated study surveys the indexed literature, characterises available data, "
            "states a falsifiable hypothesis and evaluates it with assumption-aware statistics."
        )
    )
    out.append("")

    # 4 Objectives
    out.append("## 4. Research Objectives\n")
    objectives = plan.get("objectives") or []
    out.append("\n".join(f"- {o}" for o in objectives) if objectives else "_No objectives were recorded._")
    out.append("")

    # 5 Problem statement
    out.append("## 5. Problem Statement\n")
    out.append(
        plan.get("problem_statement")
        or f"The study examines whether measurable evidence supports claims about: {state.get('research_question', '')}."
    )
    out.append("")

    # 6 Literature
    out.append("## 6. Literature Review\n")
    out.append(literature.get("summary") or "_No literature summary was produced._")
    out.append("")
    if papers:
        out.append("### 6.1 Retrieved publications\n")
        rows = []
        for index, paper in enumerate(papers, start=1):
            rows.append(
                [
                    index,
                    _link(paper.get("title") or "Untitled", paper.get("source_url")),
                    (paper.get("authors") or "unavailable")[:80],
                    _year(paper.get("publication_year")),
                    paper.get("doi") or "unavailable",
                    paper.get("source_api") or "unavailable",
                ]
            )
        out.append(table(["#", "Title", "Authors", "Year", "DOI", "Index"], rows))
        findings = literature.get("key_findings") or []
        if findings:
            out.append("### 6.2 Key findings\n")
            for finding in findings:
                out.append(f"- {finding}")
            out.append("")
        if literature.get("research_gaps"):
            out.append("### 6.3 Research gaps\n")
            out.append("\n".join(f"- {gap}" for gap in literature["research_gaps"]))
            out.append("")
        if literature.get("conflicting_findings"):
            out.append("### 6.4 Conflicting conclusions\n")
            out.append("\n".join(f"- {conflict}" for conflict in literature["conflicting_findings"]))
            out.append("")
        unavailable = {
            name: info
            for name, info in (literature.get("sources") or {}).items()
            if info.get("status") != "ok"
        }
        if unavailable:
            out.append(
                "**Unavailable sources:** "
                + ", ".join(f"{name} ({info.get('error') or 'no response'})" for name, info in unavailable.items())
                + ". No substitute content was invented.\n"
            )
    else:
        out.append(
            "> No publication records were retrieved from the configured indexes. This report therefore "
            "makes no literature claims and the evidence base is marked as unavailable.\n"
        )

    # 6.5 Literature relevance assessment
    out.append("### 6.5 Literature relevance assessment\n")
    rel_summary = literature.get("relevance_summary") or {}
    if rel_summary:
        out.append(
            "Relevance classification of retrieved records: "
            f"highly relevant {rel_summary.get('highly_relevant', 0)}, "
            f"moderately relevant {rel_summary.get('moderately_relevant', 0)}, "
            f"weakly relevant {rel_summary.get('weakly_relevant', 0)}, "
            f"irrelevant {rel_summary.get('irrelevant', 0)}. "
            "Only highly and moderately relevant records contribute to the primary evidence synthesis.\n"
        )
    if papers:
        out.append(
            table(
                ["#", "Title", "Relevance tier", "Study type", "Reason"],
                [
                    [
                        i,
                        (p.get("title") or "Untitled")[:60],
                        p.get("relevance_tier") or "unclassified",
                        p.get("study_type") or "unclassified",
                        (p.get("relevance_reason") or "")[:80],
                    ]
                    for i, p in enumerate(papers, start=1)
                ],
            )
        )
    out.append("")

    # 6.6 Evidence extraction table
    extraction = literature.get("evidence_extraction") or []
    if extraction:
        out.append("### 6.6 Evidence extraction table\n")
        rows = []
        for e in extraction:
            f = e.get("fields") or {}
            rows.append(
                [
                    (e.get("title") or "Untitled")[:50],
                    (f.get("study_design", {}).get("value") or "unavailable"),
                    (f.get("sample_size", {}).get("value") or "unavailable"),
                    (f.get("main_findings", {}).get("value") or "")[:80],
                    (f.get("effect_sizes", {}).get("value") or "unavailable"),
                ]
            )
        out.append(table(["Study", "Design", "n", "Main finding", "Effect size"], rows))
        out.append("")

    # Evidence synthesis section (before experimental results)
    out.append("## 6.7 Evidence Synthesis\n")
    synth = state.get("evidence_synthesis_results") or literature.get("evidence_synthesis") or {}
    if synth:
        out.append(f"**Studies included:** {synth.get('included_studies', len(papers))}; **certainty:** {synth.get('certainty', 'unassessed')}; **type:** {synth.get('synthesis_type', 'narrative')}.\n")
        if synth.get("consistent_findings"):
            out.append("### Consistent findings\n")
            out.append("\n".join(f"- {x}" for x in synth["consistent_findings"]))
            out.append("")
        if synth.get("conflicting_findings"):
            out.append("### Conflicting findings\n")
            out.append("\n".join(f"- {x}" for x in synth["conflicting_findings"]))
            out.append("")
        if synth.get("methodological_differences"):
            out.append("### Methodological differences\n")
            out.append("\n".join(f"- {x}" for x in synth["methodological_differences"]))
            out.append("")
        if synth.get("evidence_gaps"):
            out.append("### Evidence gaps\n")
            out.append("\n".join(f"- {x}" for x in synth["evidence_gaps"]))
            out.append("")
        out.append(f"_{synth.get('causation_note', 'Associations do not establish causation.')}_{synth.get('meta_analysis_rationale', '')}\n")
    else:
        out.append("_No evidence synthesis was performed._\n")
    out.append("")

    # 7 Methodology
    out.append("## 7. Research Methodology\n")
    out.append(plan.get("research_methodology") or plan.get("methodology_proposal") or "_No methodology recorded._")
    out.append("")
    if plan.get("task_plan"):
        out.append("### 7.1 Task plan\n")
        out.append(
            table(
                ["Step", "Agent", "Output"],
                [[i, step.get("agent", ""), step.get("output", "")] for i, step in enumerate(plan["task_plan"], 1)],
            )
        )
    if experiment.get("method_selection"):
        out.append(f"**Statistical method selection.** {experiment['method_selection']}\n")

    # 8 Dataset
    out.append("## 8. Dataset Description\n")
    if datasets:
        for dataset in datasets:
            dataset_profile = dataset.get("profile") or {}
            out.append(
                f"### {dataset.get('filename', 'dataset')}\n\n"
                f"- Records: **{dataset_profile.get('record_count', 0)}**\n"
                f"- Variables: **{dataset_profile.get('column_count', 0)}**\n"
                f"- Completeness: **{dataset_profile.get('completeness_pct', 0)}%**\n"
                f"- Duplicate rows: **{dataset_profile.get('duplicate_pct', 0)}%**\n"
                f"- Stored original: `{Path(dataset.get('stored_filename', '')).name}`\n"
                f"- Cleaned copy: `{Path(dataset.get('cleaned_filename') or '').name or 'not generated'}`\n"
            )
            schema = dataset_profile.get("schema") or []
            if schema:
                out.append("#### Variables\n")
                out.append(
                    table(
                        ["Variable", "Type", "Non-null", "Unique", "Example"],
                        [
                            [
                                column["name"],
                                column["dtype"],
                                column["non_null"],
                                column["unique"],
                                ", ".join(column["sample"])[:60],
                            ]
                            for column in schema
                        ],
                    )
                )
    else:
        out.append("No dataset was uploaded, so this study is a literature-based analysis only.\n")

    # 9 Data analysis
    out.append("## 9. Data Analysis\n")
    if profile:
        out.append(
            f"Descriptive analysis was performed on {profile.get('record_count')} records. "
            f"Cell completeness is {profile.get('completeness_pct')}%; "
            f"{len(profile.get('missing_report') or [])} variable(s) contain missing values.\n"
        )
        missing = profile.get("missing_report") or []
        if missing:
            out.append("### 9.1 Missing values\n")
            out.append(table(["Variable", "Missing", "%"], [[m["column"], m["missing"], m["missing_pct"]] for m in missing]))
        descriptive = profile.get("descriptive_statistics") or []
        if descriptive:
            out.append("### 9.2 Descriptive statistics\n")
            out.append(
                table(
                    ["Variable", "n", "Mean", "SD", "Min", "Median", "Max", "Skew"],
                    [
                        [d["column"], d["count"], d["mean"], d["std"], d["min"], d["median"], d["max"], d["skew"]]
                        for d in descriptive
                    ],
                )
            )
        pairs = profile.get("correlation_top_pairs") or []
        if pairs:
            out.append("### 9.3 Strongest pairwise associations\n")
            out.append(
                table(
                    ["Variable A", "Variable B", "Pearson r", "p", "n", "Strength"],
                    [[p["x"], p["y"], p["pearson_r"], _fmt_p(p["p_value"]), p["n"], p["strength"]] for p in pairs],
                )
            )
        outliers = profile.get("outliers") or []
        if outliers:
            out.append("### 9.4 Outliers (IQR rule)\n")
            out.append(table(["Variable", "Count", "%", "Bounds"], [[o["column"], o["count"], o["pct"], f"{o['bounds'][0]} – {o['bounds'][1]}"] for o in outliers]))
        cleaning = datasets[0].get("cleaning") if datasets else None
        if cleaning:
            out.append("### 9.5 Cleaning actions\n")
            out.append(
                f"The original upload was preserved unchanged. {len(cleaning.get('actions') or [])} cleaning "
                f"action(s) were applied to a separate copy "
                f"({cleaning.get('rows_before')} → {cleaning.get('rows_after')} rows).\n"
            )
            if cleaning.get("actions"):
                out.append(
                    table(
                        ["Action", "Variable", "Rows"],
                        [[a.get("action", ""), a.get("column", "—"), a.get("rows", "—")] for a in cleaning["actions"]],
                    )
                )
        methods = analysis.get("recommended_methods") or []
        if methods:
            out.append("### 9.6 Recommended statistical methods\n")
            out.append(table(["Method", "Rationale"], [[m["method"], m["reason"]] for m in methods]))
    else:
        out.append("No dataset was analysed. All data-dependent conclusions are therefore unavailable.\n")

    # 10 Hypothesis
    out.append("## 10. Hypothesis\n")
    primary = hypothesis.get("primary_hypothesis") or {}
    if primary:
        out.append(f"**Primary hypothesis (H1).** {primary.get('statement', '')}\n")
        out.append(f"**Null hypothesis (H0).** {primary.get('null_hypothesis', '')}\n")
        out.append(f"**Alternative hypothesis (H1, formal).** {primary.get('alternative_hypothesis', '')}\n")
        out.append(
            f"**Variables.** Dependent: `{primary.get('dependent_variable') or 'not identified'}`; "
            f"independent: {', '.join(f'`{v}`' for v in primary.get('independent_variables') or []) or 'not identified'}; "
            f"confounders considered: {', '.join(f'`{v}`' for v in primary.get('confounding_variables') or []) or 'none identified'}.\n"
        )
        out.append(f"**Expected relationship.** {primary.get('expected_relationship', 'unspecified')}\n")
        out.append(f"**Suggested test.** {primary.get('suggested_test', 'unspecified')}\n")
        out.append(f"**Justification.** {primary.get('justification', '')}\n")
        out.append(
            "> This hypothesis was generated by an AI agent from retrieved literature and dataset structure. "
            "It is a candidate for testing, not a verified fact.\n"
        )
        if len(hypothesis.get("hypotheses") or []) > 1:
            out.append("### 10.1 Additional candidate hypotheses\n")
            for item in hypothesis["hypotheses"][1:]:
                out.append(f"- **{item.get('id', 'H')}:** {item.get('statement', '')} (H0: {item.get('null_hypothesis', '')})")
            out.append("")
    else:
        out.append("No testable hypothesis was generated.\n")

    # 11 Experimental results
    out.append("## 11. Experimental Results\n")
    tests = experiment.get("tests") or []
    if tests:
        out.append(experiment.get("summary") or "")
        out.append("")
        out.append("### 11.1 Statistical tests\n")
        out.append(
            table(
                ["Test", "Variables", "n", "Statistic", "p", "Effect size", "95% CI"],
                [
                    [
                        t.get("method", ""),
                        ", ".join(str(v) for v in (t.get("variables") or [t.get("dependent_variable")]) if v),
                        t.get("n", ""),
                        f"{t.get('statistic_name', '')} = {t.get('test_statistic', '')}",
                        _fmt_p(t.get("p_value")),
                        f"{t.get('effect_size', {}).get('name', '')} = {t.get('effect_size', {}).get('value', '')}"
                        if t.get("effect_size")
                        else "n/a",
                        _fmt_ci(t.get("confidence_interval")),
                    ]
                    for t in tests
                ],
            )
        )
        regression = experiment.get("regression") or {}
        if regression.get("coefficients"):
            out.append("### 11.2 Regression model\n")
            out.append(
                f"{regression.get('method')} predicting `{regression.get('dependent_variable')}`: "
                f"R² = {regression.get('r_squared')}, adjusted R² = {regression.get('adjusted_r_squared')}, "
                f"F = {regression.get('f_statistic')}, p = {_fmt_p(regression.get('f_p_value'))}, n = {regression.get('n')}.\n"
            )
            out.append(
                table(
                    ["Predictor", "Coefficient", "SE", "p", "95% CI"],
                    [
                        [c["variable"], c["coefficient"], c["std_error"], _fmt_p(c["p_value"]), f"{c['ci_low']} – {c['ci_high']}"]
                        for c in regression["coefficients"]
                    ],
                )
            )
            if regression.get("assumptions"):
                out.append(
                    "**Model diagnostics.** "
                    + "; ".join(f"{a['name']}: {a['detail']}" for a in regression["assumptions"])
                    + "\n"
                )
        interpretations = [t.get("interpretation") for t in tests if t.get("interpretation")]
        if interpretations:
            out.append("### 11.3 Interpretation\n")
            out.append("\n".join(f"- {text}" for text in interpretations))
            out.append("")
        if charts:
            out.append("### 11.4 Charts\n")
            for chart in charts:
                out.append(f"![{chart.get('alt_text') or chart.get('title')}](charts/{chart.get('filename')})\n")
                out.append(f"*{chart.get('title')} — {chart.get('description')}*\n")
        out.append(
            f"\n**Evidence status:** `{(experiment.get('conclusion') or 'inconclusive')}`. "
            "Statistical association is reported; causal claims are not supported by this design.\n"
        )
        if experiment.get("limitations"):
            out.append("\n".join(f"- {item}" for item in experiment["limitations"]))
            out.append("")
    else:
        reason = experiment.get("reason") or "No statistical test could be executed with the available evidence."
        out.append(f"> **Experiment not executed.** {reason} No results are reported or inferred.\n")

    # 12 Discussion
    out.append("## 12. Discussion\n")
    out.append(experiment.get("discussion") or _default_discussion(literature, experiment, hypothesis))
    out.append("")
    out.append(
        "_All statements above are bounded by the retrieved evidence. Where literature was unavailable or "
        "the sample was small, the corresponding claim is explicitly marked as unsupported or inconclusive._\n"
    )

    # 13 Limitations
    out.append("## 13. Limitations\n")
    limitations: list[str] = []
    limitations.extend(experiment.get("limitations") or [])
    limitations.extend(critic.get("limitations") or [])
    if not profile:
        limitations.append("No primary dataset was provided, so no empirical test was possible.")
    if not literature.get("sources_available"):
        limitations.append("No bibliographic index responded; the literature basis is unavailable.")
    if literature.get("total_after_deduplication", 0) < 5:
        limitations.append("The literature base is small and may not represent the field.")
    limitations = list(dict.fromkeys(item for item in limitations if item))
    out.append("\n".join(f"- {item}" for item in limitations) if limitations else "_No limitations recorded._")
    out.append("")

    # 14 Conclusion
    out.append("## 14. Conclusion\n")
    conclusion_text = {
        "association_supported": (
            "At least one tested association reached the pre-specified significance level with a reported "
            "effect size. This constitutes statistical evidence of association within the analysed sample "
            "only; it does not establish causation or generalise beyond the data."
        ),
        "no_significant_association": (
            "No tested association reached the pre-specified significance level. Absence of evidence is not "
            "evidence of absence; low power or unmeasured confounders may explain the result."
        ),
        "inconclusive": (
            "The available evidence does not support a reliable conclusion. This is reported as inconclusive "
            "rather than being reframed as a finding."
        ),
    }.get(experiment.get("conclusion") or "inconclusive", "")
    out.append(conclusion_text or "No conclusion could be derived from the available evidence.")
    if not profile:
        out.append(
            "\nBecause no dataset was supplied, the conclusion is restricted to the descriptive literature "
            "picture; no empirical claim is made."
        )
    out.append("")

    # 15 Future research
    out.append("## 15. Future Research Recommendations\n")
    recommendations = list(critic.get("improvements") or [])
    recommendations.extend(literature.get("research_gaps") or [])
    if not recommendations:
        recommendations = [
            "Collect a larger, pre-registered sample that satisfies the assumptions of the chosen tests.",
            "Replicate the analysis on an independent dataset before drawing applied conclusions.",
        ]
    out.append("\n".join(f"- {item}" for item in dict.fromkeys(recommendations)))
    out.append("")

    # 16 References
    out.append("## 16. References\n")
    if papers:
        for index, paper in enumerate(papers, start=1):
            identifier = paper.get("doi") or paper.get("source_url") or "no identifier"
            out.append(
                f"{index}. {paper.get('authors') or 'Authors unavailable'} ({_year(paper.get('publication_year'))}). "
                f"*{paper.get('title') or 'Untitled'}*. {identifier}. "
                f"Retrieved from {paper.get('source_api') or 'index'}"
                + (f" (also indexed in {', '.join(paper['also_indexed_in'])})" if paper.get("also_indexed_in") else "")
                + "."
            )
        out.append("")
        out.append(
            "> References were generated directly from live bibliographic API responses. Missing metadata is "
            "marked as unavailable rather than filled in.\n"
        )
    else:
        out.append("_No references were retrieved; no citations are fabricated to fill this section._\n")

    # Appendix traceability
    out.append("## Appendix A. Evidence Traceability & Reproducibility\n")
    trace_rows = []
    for key, label in [
        ("research_plan", "Research plan"),
        ("literature_results", "Literature review"),
        ("data_analysis_results", "Data analysis"),
        ("hypothesis_results", "Hypothesis generation"),
        ("experiment_results", "Experiment"),
        ("critic_feedback", "Critic review"),
    ]:
        value = state.get(key) or {}
        trace_rows.append(
            [
                label,
                value.get("reasoning_engine") or value.get("engine") or engine,
                (value.get("completed_at") or value.get("retrieved_at") or value.get("generated_at") or "—"),
                (value.get("summary") or "recorded")[:90],
            ]
        )
    out.append(table(["Stage", "Reasoning engine", "Recorded at", "Artefact"], trace_rows))
    quality_lines = []
    for criterion in quality.get("criteria") or []:
        quality_lines.append(
            f"- **{criterion['label']}** — {criterion['score'] if criterion['score'] is not None else 'n/a'}/100 "
            f"({criterion['level']}): {criterion['explanation']}"
        )
    if quality_lines:
        out.append("### Quality rubric\n")
        out.append("\n".join(quality_lines))
        out.append("")
        out.append(f"_{quality.get('disclaimer', '')}_\n")
    out.append(
        f"**Reproducibility metadata.** Dataset checksums, statistical methods, parameters, provider/model "
        f"information and timestamps are stored with this research record (id "
        f"{state.get('research_id')}). Critic decision recorded as `{critic.get('decision', 'pending')}`"
        f" after {state.get('revision_count', 0)} revision cycle(s).\n"
    )

    return "\n".join(out)


def _default_discussion(literature: dict[str, Any], experiment: dict[str, Any], hypothesis: dict[str, Any]) -> str:
    papers = literature.get("papers") or []
    conclusion = (experiment.get("conclusion") or "inconclusive").replace("_", " ")
    if not papers and not experiment.get("tests"):
        return (
            "No literature records and no statistical results were available, so no substantive discussion "
            "is possible. The study is reported as inconclusive rather than speculatively interpreted."
        )
    parts = []
    if papers:
        parts.append(
            f"The retrieved literature ({len(papers)} records) provides the descriptive context for the "
            f"question under study{'; ' + str(literature.get('summary')) if literature.get('summary') else ''}"
        )
    if experiment.get("tests"):
        parts.append(
            f"The empirical analysis evaluated the stated hypothesis using "
            f"{len(experiment.get('tests'))} test(s), yielding an evidence status of **{conclusion}**. "
            "Interpretation is limited to the analysed sample."
        )
    else:
        parts.append(
            "Because the empirical stage did not execute, the discussion remains descriptive and does not "
            "assert any tested relationship."
        )
    return " ".join(parts)


# ------------------------------------------------------------------ PDF export
def _safe_pdf_text(text: str) -> str:
    replacements = {
        "–": "-", "—": " - ", "’": "'", "‘": "'", "“": '"', "”": '"',
        "≤": "<=", "≥": ">=", "±": "+/-", "→": "->", "×": "x", "≈": "~",
        "χ²": "chi-squared", "χ": "chi", "α": "alpha", "β": "beta", "μ": "mu",
        "σ": "sigma", "ρ": "rho", "²": "^2", "³": "^3", "•": "-", "\u00a0": " ",
    }
    for source, target in replacements.items():
        text = text.replace(source, target)
    return text.encode("latin-1", "replace").decode("latin-1")


def _inline_pdf(text: str) -> str:
    text = _safe_pdf_text(text)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", text)
    text = re.sub(r"`([^`]+)`", r'<font face="Courier">\1</font>', text)
    return text


def _parse_table_block(lines: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in lines:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", cell or "") for cell in cells):
            continue
        rows.append(cells)
    return rows


def markdown_to_pdf(
    markdown: str,
    out_path: Path,
    *,
    meta: dict[str, Any],
    charts: list[dict[str, Any]],
    title: str,
) -> Path:
    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "Body", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13.5,
        alignment=TA_JUSTIFY, spaceAfter=7,
    )
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=19, leading=23, spaceAfter=12, textColor=colors.HexColor("#1b1d29"))
    h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=13, leading=17, spaceBefore=14, spaceAfter=7, textColor=colors.HexColor("#2a2d3d"))
    h3 = ParagraphStyle("H3", parent=styles["Heading3"], fontName="Helvetica-Bold", fontSize=10.5, leading=14, spaceBefore=9, spaceAfter=5, textColor=colors.HexColor("#3b3f52"))
    quote = ParagraphStyle("Quote", parent=body, fontSize=8.8, textColor=colors.HexColor("#3f4357"), leftIndent=10, backColor=colors.HexColor("#f3f5fb"), borderPadding=6, alignment=TA_LEFT)
    bullet = ParagraphStyle("Bullet", parent=body, leftIndent=14, bulletIndent=4, spaceAfter=3)
    caption = ParagraphStyle("Caption", parent=body, fontSize=8, textColor=colors.HexColor("#5a5e70"), alignment=TA_LEFT)

    chart_paths = {str(chart.get("filename")): chart.get("path") for chart in charts}
    story: list[Any] = []
    lines = markdown.splitlines()
    index = 0
    first_heading_skipped = False

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if not stripped:
            index += 1
            continue

        if stripped.startswith("|"):
            block = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                block.append(lines[index])
                index += 1
            rows = _parse_table_block(block)
            if rows:
                header = [Paragraph(f"<b>{_inline_pdf(cell)}</b>", caption) for cell in rows[0]]
                data = [header] + [[Paragraph(_inline_pdf(cell), caption) for cell in row] for row in rows[1:]]
                column_count = max(len(row) for row in rows)
                for row in data:
                    while len(row) < column_count:
                        row.append(Paragraph("", caption))
                available = A4[0] - 3.6 * cm
                table_flowable = Table(data, colWidths=[available / column_count] * column_count, repeatRows=1)
                table_flowable.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef1fa")),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#22243a")),
                            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d7dae6")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 4),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                            ("TOPPADDING", (0, 0), (-1, -1), 3),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafbff")]),
                        ]
                    )
                )
                story.append(table_flowable)
                story.append(Spacer(1, 8))
            continue

        image_match = re.match(r"!\[[^\]]*\]\(charts/([^)]+)\)", stripped)
        if image_match:
            filename = image_match.group(1)
            path = chart_paths.get(filename)
            if path and Path(path).exists():
                try:
                    width, height = ImageReader(path).getSize()
                    target_width = 15.6 * cm
                    target_height = target_width * height / width
                    story.append(Spacer(1, 4))
                    story.append(Image(path, width=target_width, height=target_height))
                    story.append(Spacer(1, 8))
                except Exception:  # noqa: BLE001
                    story.append(Paragraph("[chart could not be embedded]", caption))
            index += 1
            continue

        if stripped.startswith("- "):
            items = []
            while index < len(lines) and lines[index].strip().startswith("- "):
                items.append(lines[index].strip()[2:])
                index += 1
            for item in items:
                story.append(Paragraph(_inline_pdf(item), bullet, bulletText="•"))
            story.append(Spacer(1, 6))
            continue

        if stripped.startswith("> "):
            block_text = []
            while index < len(lines) and lines[index].strip().startswith("> "):
                block_text.append(lines[index].strip()[2:])
                index += 1
            story.append(Paragraph(_inline_pdf(" ".join(block_text)), quote))
            story.append(Spacer(1, 8))
            continue

        if stripped.startswith("### "):
            story.append(Paragraph(_inline_pdf(stripped[4:]), h3))
            index += 1
            continue
        if stripped.startswith("## "):
            story.append(Paragraph(_inline_pdf(stripped[3:]), h2))
            index += 1
            continue
        if stripped.startswith("# "):
            if first_heading_skipped:
                story.append(Paragraph(_inline_pdf(stripped[2:]), h1))
            first_heading_skipped = True
            index += 1
            continue

        paragraph_lines = [stripped]
        index += 1
        while index < len(lines):
            candidate = lines[index].strip()
            if not candidate or candidate.startswith(("#", "- ", "> ", "|", "![")):
                break
            paragraph_lines.append(candidate)
            index += 1
        story.append(Paragraph(_inline_pdf(" ".join(paragraph_lines)), body))

    def _footer(canvas, doc):  # pragma: no cover - drawing callback
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#7a7e91"))
        canvas.drawString(1.8 * cm, 1.2 * cm, _safe_pdf_text(f"{title[:80]} — research #{meta.get('research_id')}"))
        canvas.drawRightString(A4[0] - 1.8 * cm, 1.2 * cm, f"Page {doc.page}")
        canvas.restoreState()

    # Cover block
    cover: list[Any] = [
        Spacer(1, 5.0 * cm),
        Paragraph(_inline_pdf(title), ParagraphStyle("Cover", parent=h1, fontSize=25, leading=30)),
        Spacer(1, 0.6 * cm),
        Paragraph(_inline_pdf(f"Research question: {meta.get('research_question', '')}"), body),
        Spacer(1, 1.0 * cm),
    ]
    cover_table = Table(
        [
            ["Generated", _safe_pdf_text(str(meta.get("generated_at", "")))],
            ["Reasoning engine", _safe_pdf_text(str(meta.get("engine", "")))],
            ["Model", _safe_pdf_text(str(meta.get("model", "n/a")))],
            ["Critic decision", _safe_pdf_text(str(meta.get("approval_status", "")))],
            ["Revision cycles", str(meta.get("revision_count", 0))],
            ["Report ID", f"R-{meta.get('research_id')}"],
        ],
        colWidths=[4.5 * cm, 10.5 * cm],
    )
    cover_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#4a4e63")),
                ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#e3e6ef")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    cover.append(cover_table)
    cover.append(Spacer(1, 1.2 * cm))
    cover.append(
        Paragraph(
            _safe_pdf_text(
                "Automated research report. Citations come from live bibliographic APIs; statistics are "
                "computed directly from the supplied data. Model-generated interpretation is labelled. "
                "Correlation does not establish causation."
            ),
            quote,
        )
    )
    cover.append(PageBreak())

    document = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title=title,
        author="Aperture Scientific Research Platform",
        subject=str(meta.get("research_question", ""))[:200],
    )
    document.build(cover + story, onFirstPage=_footer, onLaterPages=_footer)
    return out_path


def write_report_files(
    state: dict[str, Any],
    research_id: int,
    markdown: str,
    *,
    meta: dict[str, Any],
    title: str,
) -> dict[str, Any]:
    directory = report_dir(research_id)
    markdown_path = directory / "research_report.md"
    markdown_path.write_text(markdown, encoding="utf-8")
    pdf_path = directory / "research_report.pdf"
    charts = (state.get("experiment_results") or {}).get("charts") or []
    markdown_to_pdf(markdown, pdf_path, meta={**meta, "research_id": research_id}, charts=charts, title=title)
    return {
        "markdown_path": str(markdown_path),
        "pdf_path": str(pdf_path),
        "markdown_bytes": markdown_path.stat().st_size,
        "pdf_bytes": pdf_path.stat().st_size,
        "word_count": len(re.findall(r"\S+", markdown)),
    }
