"""Scientific report assembly: journal-style Markdown source plus a typeset PDF export.

The Markdown document is the source of truth and is deliberately structured as a
print-ready journal article: cover block, executive summary, ten numbered
chapters, references and appendices.  The PDF renderer works from that same
Markdown so both outputs always share one information architecture.
"""
from __future__ import annotations

import json
import logging
import re
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    Image,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    NextPageTemplate,
    Table,
    TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

from .storage import chart_dir, report_dir

logger = logging.getLogger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parents[2]
FONT_DIR = BACKEND_ROOT / "assets" / "fonts"

INK = "#18202f"
ACCENT = "#2f5d62"
MUTED = "#667085"
RULE = "#d8dce3"
PALE = "#f4f6f8"
PROVISIONAL = "#8a4b2a"

# --------------------------------------------------------------------------- fonts


def _font_names() -> dict[str, str]:
    """Register the bundled Inter / Source Serif 4 files, falling back gracefully."""
    available = {
        "sans": FONT_DIR / "Inter-Regular.ttf",
        "sans-medium": FONT_DIR / "Inter-Medium.ttf",
        "sans-semibold": FONT_DIR / "Inter-SemiBold.ttf",
        "sans-italic": FONT_DIR / "Inter-Italic.ttf",
        "serif": FONT_DIR / "SourceSerif4-Regular.ttf",
        "serif-semibold": FONT_DIR / "SourceSerif4-SemiBold.ttf",
        "serif-italic": FONT_DIR / "SourceSerif4-Italic.ttf",
    }
    if not all(path.exists() for path in available.values()):
        logger.warning("Report fonts are missing; falling back to built-in PDF fonts")
        return {
            "sans": "Helvetica",
            "sans-medium": "Helvetica",
            "sans-semibold": "Helvetica-Bold",
            "sans-italic": "Helvetica-Oblique",
            "serif": "Times-Roman",
            "serif-semibold": "Times-Bold",
            "serif-italic": "Times-Italic",
        }
    names = {
        "sans": "Inter",
        "sans-medium": "Inter-Medium",
        "sans-semibold": "Inter-SemiBold",
        "sans-italic": "Inter-Italic",
        "serif": "SourceSerif",
        "serif-semibold": "SourceSerif-SemiBold",
        "serif-italic": "SourceSerif-Italic",
    }
    registered = set(pdfmetrics.getRegisteredFontNames())
    for key, path in available.items():
        name = names[key]
        if name not in registered:
            pdfmetrics.registerFont(TTFont(name, str(path)))
    try:
        pdfmetrics.registerFontFamily(
            "SourceSerif",
            normal="SourceSerif",
            bold="SourceSerif-SemiBold",
            italic="SourceSerif-Italic",
            boldItalic="SourceSerif-SemiBold",
        )
        pdfmetrics.registerFontFamily(
            "Inter",
            normal="Inter",
            bold="Inter-SemiBold",
            italic="Inter-Italic",
            boldItalic="Inter-SemiBold",
        )
    except Exception:  # noqa: BLE001 - font family registration is best-effort
        pass
    return names


# ----------------------------------------------------------------------- helpers


def _esc(text: Any) -> str:
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def _year(value: Any) -> str:
    return str(value) if value else "n.d."


def _link(text: str, url: str | None) -> str:
    if not url:
        return text
    return f"[{text}]({url})"


def _doi_url(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if value.startswith("http"):
        return value
    return f"https://doi.org/{value}"


def _date_long(value: Any) -> str:
    if isinstance(value, datetime):
        stamp = value
    else:
        try:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return str(value or "unavailable")
    return f"{stamp.day} {stamp.strftime('%B %Y')}"


def _date_time(value: Any) -> str:
    if not value:
        return "—"
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return str(value)[:24]
    return f"{stamp.day} {stamp.strftime('%b %Y, %H:%M')} UTC"


def _model_label(value: Any) -> str:
    parsed = value
    if isinstance(value, str) and value.strip().startswith("{"):
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = value
    if isinstance(parsed, dict):
        provider = str(parsed.get("provider") or "").strip()
        model = str(parsed.get("model") or parsed.get("last_engine") or "").strip()
        label = " · ".join(part for part in (provider, model) if part)
        return label or "not recorded"
    return str(parsed or "not recorded")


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


def table(headers: list[str], rows: list[list[Any]]) -> str:
    if not rows:
        return "_No records available._\n"
    lines = ["| " + " | ".join(_esc(h) for h in headers) + " |"]
    lines.append("|" + "|".join(["---"] * len(headers)) + "|")
    for row in rows:
        lines.append("| " + " | ".join(_esc(cell) for cell in row) + " |")
    return "\n".join(lines) + "\n"


def _excerpt(value: Any, limit: int = 260) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return f"{cut}…"


def _caption(kind: str, number: int, text: str) -> str:
    return f"*{kind} {number}. {text}*\n"


def _bullets(items: list[str], empty: str = "_None recorded._") -> str:
    cleaned = [item for item in (items or []) if str(item).strip()]
    if not cleaned:
        return empty + "\n"
    return "\n".join(f"- {item}" for item in cleaned) + "\n"


def _figure_block(figure: dict[str, Any], number: int) -> str:
    alt = _esc(figure.get("alt_text") or figure.get("title") or "Figure")
    return (
        f"![{alt}](charts/{figure['filename']})\n\n"
        f"*Figure {number}. {figure['title']}. {figure.get('description', '')}*\n"
    )


# ------------------------------------------------------------------------ figures


def plan_figures(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Describe the report figures that the stored state can legitimately support.

    A figure is only planned when its underlying data exists; nothing is drawn
    from placeholder or illustrative numbers.
    """
    plan = state.get("research_plan") or {}
    literature = state.get("literature_results") or {}
    hypothesis = state.get("hypothesis_results") or {}
    papers = literature.get("papers") or []
    relevance = literature.get("relevance_summary") or {}
    figures: list[dict[str, Any]] = []

    if plan or state.get("timestamps"):
        figures.append(
            {
                "key": "workflow",
                "filename": "fig-research-workflow.png",
                "title": "Research workflow and execution status",
                "description": (
                    "Stages of the multi-agent pipeline, generated from the recorded execution "
                    "state. Filled markers denote stages that produced an artefact in this record."
                ),
            }
        )

    retrieved = literature.get("total_retrieved") or len(papers)
    if retrieved:
        figures.append(
            {
                "key": "screening",
                "filename": "fig-literature-screening.png",
                "title": "Literature screening funnel",
                "description": (
                    "Records retrieved from bibliographic indexes, duplicates removed, records "
                    "screened, and records retained as primary evidence."
                ),
            }
        )

    if relevance and sum(int(value or 0) for value in relevance.values()):
        figures.append(
            {
                "key": "relevance",
                "filename": "fig-evidence-relevance.png",
                "title": "Evidence relevance distribution",
                "description": (
                    "Distribution of screened records across the relevance tiers assigned by the "
                    "deterministic screening step."
                ),
            }
        )

    if hypothesis.get("primary_hypothesis"):
        figures.append(
            {
                "key": "framework",
                "filename": "fig-research-framework.png",
                "title": "Research framework and hypothesis structure",
                "description": (
                    "Conceptual framework linking the research question, primary hypothesis, "
                    "operational variables and the designated test."
                ),
            }
        )
    return figures


def _matplotlib():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    for name in ("Inter-Regular.ttf", "Inter-SemiBold.ttf", "Inter-Medium.ttf"):
        path = FONT_DIR / name
        if path.exists():
            font_manager.fontManager.addfont(str(path))
    return plt


def _figure_canvas(plt, width: float, height: float):
    fig, ax = plt.subplots(figsize=(width, height), dpi=220)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_xticks([])
    ax.set_yticks([])
    return fig, ax


def _text(ax, x, y, value, size=9, weight="normal", color=INK, ha="center", va="center", **kwargs):
    return ax.text(
        x, y, value, fontsize=size, fontweight=weight, color=color, ha=ha, va=va,
        family="Inter", linespacing=1.35, **kwargs
    )


def _render_workflow(plt, state: dict[str, Any], path: Path) -> None:
    stages = [
        ("Research design", "research_plan", "plan"),
        ("Literature retrieval", "literature_results", "papers"),
        ("Data analysis", "data_analysis_results", "profile"),
        ("Hypothesis generation", "hypothesis_results", "primary_hypothesis"),
        ("Statistical evaluation", "experiment_results", "tests"),
        ("Evidence synthesis", "evidence_synthesis_results", "consistent_findings"),
        ("Critic review", "critic_feedback", "decision"),
        ("Report assembly", "final_report", "markdown"),
    ]
    rows: list[tuple[str, bool, str]] = []
    for label, key, marker in stages:
        value = state.get(key) or {}
        if key == "final_report":
            done = bool(value)
        elif key == "literature_results":
            done = bool(value.get("papers"))
        elif key == "data_analysis_results":
            done = bool(value.get("profile"))
        elif key == "experiment_results":
            done = bool(value.get("tests"))
        elif key == "evidence_synthesis_results":
            done = (
                bool(value.get(marker))
                or bool(value.get("completed_at"))
                or bool((state.get("literature_results") or {}).get("evidence_synthesis"))
            )
        else:
            done = bool(value.get(marker)) or bool(value.get("completed_at"))
        note = "executed" if done else "no artefact"
        if key == "data_analysis_results":
            note = "executed" if done else "no dataset"
        elif key == "experiment_results" and not done:
            note = "not executed"
        rows.append((label, done, note))

    fig, ax = _figure_canvas(plt, 6.6, 0.48 * len(rows) + 0.9)
    top = len(rows)
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.4, top + 0.2)
    ax.plot([0.35, 0.35], [0.55, top - 0.45], color=RULE, linewidth=1.1, zorder=1)
    for index, (label, done, note) in enumerate(rows):
        y = top - index - 0.35
        ax.scatter([0.35], [y], s=52, zorder=3,
                   facecolor=ACCENT if done else "white",
                   edgecolor=ACCENT if done else "#b6bcc7", linewidth=1.1)
        _text(ax, 0.75, y, label, size=9.2, weight="600", ha="left")
        _text(ax, 6.15, y, note, size=7.8, color=MUTED, ha="left")
    fig.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.02)
    fig.savefig(path, dpi=220, facecolor="white")
    plt.close(fig)


def _render_funnel(plt, literature: dict[str, Any], path: Path) -> None:
    papers = literature.get("papers") or []
    retrieved = int(literature.get("total_retrieved") or len(papers))
    deduplicated = int(literature.get("total_after_deduplication") or len(papers))
    primary = literature.get("primary_paper_count")
    primary = int(primary) if primary is not None else len(papers)
    stages = [
        ("Records retrieved", retrieved),
        ("After duplicate removal", deduplicated),
        ("Retained as primary evidence", min(primary, deduplicated)),
    ]
    fig, ax = _figure_canvas(plt, 6.6, 2.1)
    maximum = max(count for _, count in stages) or 1
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.3, len(stages))
    for index, (label, count) in enumerate(stages):
        y = len(stages) - index - 0.5
        width = 5.3 * (count / maximum)
        ax.barh(y, width, left=3.15, height=0.42, color=[ACCENT, "#5d8489", "#a8bfc1"][index], edgecolor="none")
        _text(ax, 0.05, y, label, size=8.6, ha="left")
        _text(ax, 8.9, y, f"{count}", size=10, weight="600", ha="right", color=INK)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.94, bottom=0.06)
    fig.savefig(path, dpi=220, facecolor="white")
    plt.close(fig)


def _render_relevance(plt, literature: dict[str, Any], path: Path) -> None:
    summary = literature.get("relevance_summary") or {}
    order = ["highly_relevant", "moderately_relevant", "weakly_relevant", "irrelevant"]
    labels = ["Highly relevant", "Moderately relevant", "Weakly relevant", "Irrelevant"]
    counts = [int(summary.get(key) or 0) for key in order]
    fig, ax = _figure_canvas(plt, 6.6, 2.1)
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.6, len(order) - 0.4)
    maximum = max(counts) or 1
    for index, (label, count) in enumerate(zip(labels, counts)):
        y = len(order) - index - 0.6
        ax.barh(y, 5.3 * (count / maximum) if maximum else 0.01, left=3.15, height=0.4,
                color=ACCENT if index < 2 else "#9aa4b1", edgecolor="none")
        _text(ax, 0.05, y, label, size=8.6, ha="left")
        _text(ax, 8.9, y, str(count), size=10, weight="600", ha="right")
    fig.subplots_adjust(left=0.02, right=0.98, top=0.94, bottom=0.06)
    fig.savefig(path, dpi=220, facecolor="white")
    plt.close(fig)


def _wrap(value: str, width: int) -> str:
    return "\n".join(textwrap.wrap(value, width=width)) if value else ""


def _render_framework(plt, state: dict[str, Any], path: Path) -> None:
    hypothesis = (state.get("hypothesis_results") or {}).get("primary_hypothesis") or {}
    question = _wrap(str(state.get("research_question") or ""), 34)
    statement = _wrap(str(hypothesis.get("statement") or ""), 40)
    dependent = str(hypothesis.get("dependent_variable") or "not identified")
    independent = ", ".join(hypothesis.get("independent_variables") or []) or "not identified"
    test = str(hypothesis.get("suggested_test") or "not specified")
    evidence = (state.get("experiment_results") or {}).get("conclusion") or "not evaluated"

    fig, ax = _figure_canvas(plt, 6.6, 2.9)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5.2)

    def box(x, y, w, h, title, body, fill):
        ax.add_patch(plt.Rectangle((x, y), w, h, facecolor=fill, edgecolor=RULE, linewidth=0.9))
        _text(ax, x + 0.16, y + h - 0.22, title.upper(), size=6.6, weight="600", color=MUTED, ha="left")
        _text(ax, x + 0.16, y + h - 0.55, body, size=7.4, color=INK, ha="left", va="top")

    box(0.1, 3.1, 4.2, 1.8, "Research question", question, PALE)
    box(5.4, 3.1, 4.5, 1.8, "Primary hypothesis", statement, "#eef3f3")
    box(0.1, 0.35, 2.6, 1.9, "Independent variables", _wrap(independent, 24), PALE)
    box(3.0, 0.35, 2.8, 1.9, "Dependent variable", _wrap(dependent, 26), PALE)
    box(6.2, 0.35, 3.7, 1.9, "Designated test / evidence", _wrap(f"{test}. Evidence: {evidence}.", 34), PALE)
    ax.annotate("", xy=(5.4, 4.0), xytext=(4.3, 4.0),
                arrowprops=dict(arrowstyle="-|>", color=ACCENT, linewidth=1.1))
    ax.plot([7.65, 7.65], [3.1, 2.25], color=ACCENT, linewidth=1.1)
    ax.plot([0.1, 9.9], [2.25, 2.25], color=ACCENT, linewidth=1.1)
    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    fig.savefig(path, dpi=220, facecolor="white")
    plt.close(fig)


def render_report_figures(state: dict[str, Any], research_id: int) -> list[dict[str, Any]]:
    """Render the planned figures and return their metadata with absolute paths."""
    figures = plan_figures(state)
    if not figures:
        return []
    plt = _matplotlib()
    directory = chart_dir(research_id)
    for figure in figures:
        path = directory / figure["filename"]
        try:
            if figure["key"] == "workflow":
                _render_workflow(plt, state, path)
            elif figure["key"] == "screening":
                _render_funnel(plt, state.get("literature_results") or {}, path)
            elif figure["key"] == "relevance":
                _render_relevance(plt, state.get("literature_results") or {}, path)
            elif figure["key"] == "framework":
                _render_framework(plt, state, path)
            figure["path"] = str(path)
            figure["alt_text"] = f"{figure['title']}. {figure['description']}"
        except Exception as exc:  # noqa: BLE001 - a failed figure must not break the report
            logger.warning("Report figure %s failed: %s", figure["key"], exc)
            figure["path"] = None
    return figures


# ----------------------------------------------------------------------- markdown


def build_markdown(state: dict[str, Any], meta: dict[str, Any]) -> str:
    plan = state.get("research_plan") or {}
    literature = state.get("literature_results") or {}
    analysis = state.get("data_analysis_results") or {}
    hypothesis = state.get("hypothesis_results") or {}
    experiment = state.get("experiment_results") or {}
    critic = state.get("critic_feedback") or {}
    quality = state.get("quality_assessment") or {}
    evidence_synthesis = state.get("evidence_synthesis_results") or literature.get("evidence_synthesis") or {}
    papers = literature.get("papers") or []
    profile = analysis.get("profile") or {}
    datasets = analysis.get("datasets") or []
    charts = experiment.get("charts") or []
    figures = plan_figures(state)

    title = plan.get("research_title") or state.get("research_title") or "Untitled research"
    question = state.get("research_question", "")
    domain = state.get("research_domain") or plan.get("domain") or "General science"
    generated = meta.get("generated_at") or datetime.now(timezone.utc).isoformat(timespec="seconds")
    engine = meta.get("engine") or state.get("engine") or "deterministic-rules"
    approval = (critic.get("decision") or state.get("approval_status") or "pending").replace("_", " ")
    approved = str(critic.get("decision") or state.get("approval_status") or "").lower() == "approved"
    status_label = "Approved" if approved else "Provisional — awaiting approval"

    ref_for = {p.get("id") or p.get("title"): index + 1 for index, p in enumerate(papers)}
    table_no = 0
    figure_no = {figure["key"]: index + 1 for index, figure in enumerate(figures)}

    def cite(paper: dict[str, Any]) -> str:
        number = ref_for.get(paper.get("id") or paper.get("title"))
        return f"[{number}]" if number else ""

    def next_table(caption: str) -> str:
        nonlocal table_no
        table_no += 1
        return _caption("Table", table_no, caption)

    out: list[str] = []
    # ---------------------------------------------------------------- cover block
    out.append(f"# {title}\n")
    out.append(
        f"**Research question:** {question}  \n"
        f"**Research ID:** R-{int(state.get('research_id') or meta.get('research_id') or 0):03d}  \n"
        f"**Domain:** {domain}  \n"
        f"**Generated:** {_date_long(generated)}  \n"
        f"**Report status:** {status_label}  \n"
        f"**Authoring system:** Aperture Scientific Research Platform — multi-agent AI workflow\n"
    )
    out.append(
        "> **Scientific integrity notice.** Statistics and citations in this report are produced by "
        "deterministic code against real data and live bibliographic APIs. Narrative interpretation "
        "produced by a language model is labelled with the reasoning engine. Associations reported "
        "here are not evidence of causation, and AI-generated hypotheses are not established findings.\n"
    )
    out.append("<!-- aperture:cover-end -->\n")

    # --------------------------------------------------------- executive summary
    with_abstract = sum(1 for p in papers if p.get("abstract"))
    abstract_note = (
        f"{with_abstract} of {len(papers)} records expose an abstract."
        if papers and with_abstract == len(papers)
        else f"{with_abstract} of {len(papers)} records expose an abstract; the remainder are cited at metadata level only."
        if papers
        else "No publication records were retrieved."
    )
    strength = (experiment.get("conclusion") or "inconclusive").replace("_", " ")
    dataset_line = (
        f"{profile.get('record_count', 0)} records across {profile.get('column_count', 0)} variables"
        if profile
        else "no dataset was supplied"
    )
    tests = experiment.get("tests") or []
    methodology = plan.get("research_methodology") or plan.get("methodology_proposal") or ""
    main_findings: list[str] = []
    if literature.get("key_findings"):
        main_findings.extend(str(item) for item in literature["key_findings"][:3])
    for test in tests[:3]:
        if test.get("interpretation"):
            main_findings.append(str(test["interpretation"]))
    if not main_findings:
        main_findings.append(
            "No empirical finding could be established from the supplied evidence; the report is "
            "explicitly inconclusive."
        )
    limitations_summary = list(dict.fromkeys(list(experiment.get("limitations") or []) + list(critic.get("limitations") or [])))
    if not profile:
        limitations_summary.append("No primary dataset was provided, so no empirical test was possible.")
    if not literature.get("sources_available"):
        limitations_summary.append("No bibliographic index responded; the literature basis is unavailable.")

    out.append("## Executive Summary\n")
    out.append(
        "| Field | Summary |\n|---|---|\n"
        f"| Research question | {_esc(question)} |\n"
        f"| Purpose | {_esc((plan.get('objectives') or ['Establish the current evidence base for the research question.'])[0])} |\n"
        f"| Methodology | {_esc(methodology[:320] or 'Automated literature review, evidence extraction and, where data allow, statistical evaluation.')} |\n"
        f"| Main findings | {'; '.join(_esc(item) for item in main_findings[:4])} |\n"
        f"| Evidence status | {_esc(strength.capitalize())}. {len(papers)} bibliographic record(s) screened; "
        f"{dataset_line}; {len(tests)} statistical test(s) executed. |\n"
        f"| Key limitations | {_esc('; '.join(limitations_summary[:4]) or 'None recorded.')} |\n"
    )
    out.append(
        f"_{abstract_note} The quality rubric places this study at "
        f"{quality.get('overall', {}).get('level', 'unavailable')} level, which reflects evidence "
        "completeness rather than scientific validity._\n"
    )

    # -------------------------------------------------------- 1. Introduction
    out.append("## 1. Introduction and Research Objectives\n")
    out.append("### 1.1 Research background\n")
    out.append(
        plan.get("background")
        or f"The study is situated in the domain **{domain}**. Background claims are limited to the "
        "research plan and retrieved records; no external facts were added."
    )
    out.append("")
    out.append("### 1.2 Problem statement\n")
    out.append(
        plan.get("problem_statement")
        or f"This study examines whether measurable evidence supports claims about: {question}."
    )
    out.append("")
    out.append("### 1.3 Research objectives\n")
    out.append(_bullets(plan.get("objectives") or []))
    out.append("### 1.4 Research questions\n")
    questions = plan.get("research_questions") or []
    out.append(_bullets(questions or [question]))
    if plan.get("scope"):
        out.append("### 1.5 Scope\n")
        scope = plan["scope"]
        if isinstance(scope, dict):
            for label, key in (("In scope", "in_scope"), ("Out of scope", "out_of_scope")):
                values = scope.get(key) or []
                if values:
                    out.append(f"**{label}.**\n")
                    out.append(_bullets(list(values)))
        else:
            out.append(str(scope) + "\n")

    # -------------------------------------------------------- 2. Literature
    out.append("## 2. Literature Review\n")
    out.append("### 2.1 Search strategy and coverage\n")
    sources = literature.get("sources") or {}
    attempted = literature.get("sources_attempted") or list(sources.keys())
    available = literature.get("sources_available") or [name for name, info in sources.items() if info.get("status") == "ok"]
    queries = literature.get("queries") or ([literature.get("query")] if literature.get("query") else [])
    retrieved_count = literature.get("total_retrieved") or len(papers)
    out.append(
        f"{retrieved_count} bibliographic records were retrieved from "
        f"{len(available)} of {len(attempted) or len(available)} configured indexes "
        f"({', '.join(available) or 'no index available'}). "
        + (f"Search queries: {'; '.join(str(q) for q in queries)}. " if queries else "")
        + (
            f"After duplicate removal, {literature.get('total_after_deduplication', len(papers))} unique "
            f"records were screened and {literature.get('primary_paper_count', len(papers))} were retained "
            "as primary evidence. "
        )
        + "Coverage is limited to the records returned at execution time; absence of a paper here is not "
        "evidence that it does not exist.\n"
    )
    out.append("### 2.2 Overview of the retrieved literature\n")
    out.append(literature.get("summary") or "_No literature summary was produced._\n")
    if literature.get("key_findings"):
        out.append("### 2.3 Key findings\n")
        out.append(_bullets(literature["key_findings"]))
    out.append("### 2.4 Screening and relevance\n")
    relevance = literature.get("relevance_summary") or {}
    if relevance:
        out.append(
            f"Records were classified as highly relevant ({relevance.get('highly_relevant', 0)}), "
            f"moderately relevant ({relevance.get('moderately_relevant', 0)}), weakly relevant "
            f"({relevance.get('weakly_relevant', 0)}) and irrelevant ({relevance.get('irrelevant', 0)}). "
            "Only highly and moderately relevant records contribute to the primary evidence synthesis.\n"
        )
    if "screening" in figure_no:
        out.append(_figure_block(next(f for f in figures if f["key"] == "screening"), figure_no["screening"]))
    if "relevance" in figure_no:
        out.append(_figure_block(next(f for f in figures if f["key"] == "relevance"), figure_no["relevance"]))
    if papers and relevance:
        out.append(
            table(
                ["#", "Record", "Relevance", "Study type"],
                [
                    [
                        index,
                        f"{p.get('title') or 'Untitled'} — {p.get('authors') or 'authors unavailable'} ({_year(p.get('publication_year'))})",
                        p.get("relevance_tier") or "unclassified",
                        p.get("study_type") or "unclassified",
                    ]
                    for index, p in enumerate(papers, start=1)
                ],
            )
        )
        out.append(next_table("Relevance classification of screened records."))
    out.append("### 2.5 Publication records\n")
    if papers:
        out.append(
            table(
                ["#", "Publication", "DOI"],
                [
                    [
                        index,
                        f"**{p.get('title') or 'Untitled'}** — {p.get('authors') or 'authors unavailable'} "
                        f"({_year(p.get('publication_year'))}). {p.get('source_api') or 'index'}. "
                        + ("Abstract available." if p.get("abstract") else "Abstract unavailable at source."),
                        _link(p.get("doi") or "unavailable", _doi_url(p.get("doi")) or p.get("source_url")),
                    ]
                    for index, p in enumerate(papers, start=1)
                ],
            )
        )
        out.append(next_table(f"Publication records retained for review (n = {len(papers)}). Full abstracts are reproduced in Appendix B."))
    else:
        out.append(
            "> **Literature unavailable.** No publication records were retrieved from the configured "
            "indexes. This report makes no literature claims and the evidence base is marked as "
            "unavailable rather than filled with substitute content.\n"
        )
    if literature.get("research_gaps") or literature.get("conflicting_findings"):
        out.append("### 2.6 Research gaps and conflicting evidence\n")
        if literature.get("conflicting_findings"):
            out.append("**Conflicting conclusions.**\n")
            out.append(_bullets(literature["conflicting_findings"]))
        if literature.get("research_gaps"):
            out.append("**Gaps in the retrieved literature.**\n")
            out.append(_bullets(literature["research_gaps"]))
    unavailable = {name: info for name, info in sources.items() if info.get("status") != "ok"}
    if unavailable:
        out.append(
            "> **Unavailable sources.** "
            + ", ".join(f"{name} ({info.get('error') or 'no response'})" for name, info in unavailable.items())
            + ". No substitute content was invented.\n"
        )

    # -------------------------------------------------------- 3. Methodology
    out.append("## 3. Research Methodology\n")
    out.append("### 3.1 Research design and workflow\n")
    out.append(
        "The investigation is executed by a fixed multi-agent pipeline. Each stage records its own "
        "artefact, so every statement in this report can be traced to a stage that produced it.\n"
    )
    if "workflow" in figure_no:
        out.append(_figure_block(next(f for f in figures if f["key"] == "workflow"), figure_no["workflow"]))
    out.append("### 3.2 Method\n")
    out.append(methodology or "_No methodology was recorded for this study._\n")
    out.append("### 3.3 Data sources and dataset profile\n")
    if datasets:
        for dataset in datasets:
            dataset_profile = dataset.get("profile") or {}
            out.append(
                f"**{dataset.get('filename', 'dataset')}** — {dataset_profile.get('record_count', 0)} records, "
                f"{dataset_profile.get('column_count', 0)} variables, "
                f"{dataset_profile.get('completeness_pct', 0)}% cell completeness, "
                f"{dataset_profile.get('duplicate_pct', 0)}% duplicate rows. The original upload is preserved "
                "unchanged; cleaning, where applied, writes a separate copy.\n"
            )
    else:
        out.append(
            "> **Data unavailable.** No dataset was submitted for this study. It is therefore a "
            "literature-based analysis only, and every data-dependent result in this report is marked "
            "as unavailable. No illustrative or synthetic data were introduced.\n"
        )
    out.append("### 3.4 Data quality and preparation\n")
    if profile:
        out.append(
            f"Descriptive profiling covered {profile.get('record_count')} records. Cell completeness is "
            f"{profile.get('completeness_pct')}%, and {len(profile.get('missing_report') or [])} variable(s) "
            "contain missing values.\n"
        )
        missing = profile.get("missing_report") or []
        if missing:
            out.append(
                table(["Variable", "Missing", "%"], [[m["column"], m["missing"], m["missing_pct"]] for m in missing])
            )
            out.append(next_table("Variables containing missing values."))
        descriptive = profile.get("descriptive_statistics") or []
        if descriptive:
            out.append(
                table(
                    ["Variable", "n", "Mean", "SD", "Min", "Median", "Max", "Skew"],
                    [
                        [d["column"], d["count"], d["mean"], d["std"], d["min"], d["median"], d["max"], d["skew"]]
                        for d in descriptive
                    ],
                )
            )
            out.append(next_table("Descriptive statistics for analysed variables."))
        pairs = profile.get("correlation_top_pairs") or []
        if pairs:
            out.append(
                table(
                    ["Variable A", "Variable B", "Pearson r", "p", "n", "Strength"],
                    [[p["x"], p["y"], p["pearson_r"], _fmt_p(p["p_value"]), p["n"], p["strength"]] for p in pairs],
                )
            )
            out.append(next_table("Strongest pairwise associations. Correlation does not imply causation."))
        outliers = profile.get("outliers") or []
        if outliers:
            out.append(
                table(
                    ["Variable", "Count", "%", "IQR bounds"],
                    [[o["column"], o["count"], o["pct"], f"{o['bounds'][0]} – {o['bounds'][1]}"] for o in outliers],
                )
            )
            out.append(next_table("Outliers flagged by the interquartile-range rule."))
        cleaning = datasets[0].get("cleaning") if datasets else None
        if cleaning and cleaning.get("actions"):
            out.append(
                f"{len(cleaning['actions'])} cleaning action(s) were applied to a separate copy "
                f"({cleaning.get('rows_before')} → {cleaning.get('rows_after')} rows).\n"
            )
            out.append(
                table(
                    ["Action", "Variable", "Rows"],
                    [[a.get("action", ""), a.get("column", "—"), a.get("rows", "—")] for a in cleaning["actions"]],
                )
            )
            out.append(next_table("Data cleaning actions applied to the analysis copy."))
    else:
        out.append(
            "_No dataset was analysed, so data-quality assessment, descriptive statistics and "
            "assumption checks are unavailable._\n"
        )
    out.append("### 3.5 Statistical methods\n")
    methods = analysis.get("recommended_methods") or []
    if methods:
        out.append(
            table(["Method", "Rationale"], [[m["method"], m["reason"]] for m in methods])
        )
        out.append(next_table("Statistical methods recommended for the available variable types."))
    if experiment.get("method_selection"):
        out.append(f"**Selected method.** {experiment['method_selection']}\n")
    if not methods and not experiment.get("method_selection"):
        out.append("_No statistical method was selected because no analysable dataset was available._\n")
    if plan.get("task_plan"):
        out.append("### 3.6 Execution task plan\n")
        out.append(
            table(
                ["Step", "Agent", "Output"],
                [[i, step.get("agent", ""), step.get("output", "")] for i, step in enumerate(plan["task_plan"], 1)],
            )
        )
        out.append(next_table("Planned execution steps and their responsible agents."))

    # ------------------------------------------------- 4. Hypotheses & framework
    out.append("## 4. Hypotheses and Research Framework\n")
    primary = hypothesis.get("primary_hypothesis") or {}
    if primary:
        out.append("### 4.1 Primary hypothesis\n")
        out.append(f"**Hypothesis (H1).** {primary.get('statement', '')}\n")
        out.append(f"**Null hypothesis (H0).** {primary.get('null_hypothesis', '')}\n")
        out.append(f"**Alternative hypothesis.** {primary.get('alternative_hypothesis', '')}\n")
        out.append(
            "> This hypothesis was generated by an AI agent from retrieved literature and dataset "
            "structure. It is a candidate for testing, not a verified fact.\n"
        )
        out.append("### 4.2 Operational definitions and variables\n")
        out.append(
            table(
                ["Element", "Definition"],
                [
                    ["Dependent variable", primary.get("dependent_variable") or "not identified"],
                    ["Independent variables", ", ".join(primary.get("independent_variables") or []) or "not identified"],
                    ["Confounders considered", ", ".join(primary.get("confounding_variables") or []) or "none identified"],
                    ["Expected relationship", primary.get("expected_relationship") or "unspecified"],
                    ["Designated test", primary.get("suggested_test") or "unspecified"],
                ],
            )
        )
        out.append(next_table("Operational definitions of the primary hypothesis."))
        if primary.get("justification"):
            out.append(f"**Justification.** {primary['justification']}\n")
        out.append("### 4.3 Research framework\n")
        if "framework" in figure_no:
            out.append(_figure_block(next(f for f in figures if f["key"] == "framework"), figure_no["framework"]))
        else:
            out.append("_The framework diagram requires a generated hypothesis and was not produced._\n")
        extra = (hypothesis.get("hypotheses") or [])[1:]
        if extra:
            out.append("### 4.4 Additional candidate hypotheses\n")
            out.append(
                table(
                    ["ID", "Statement", "Null hypothesis"],
                    [[item.get("id", "H"), item.get("statement", ""), item.get("null_hypothesis", "")] for item in extra],
                )
            )
            out.append(next_table("Additional candidate hypotheses generated for this study."))
    else:
        out.append(
            "> **No testable hypothesis was generated.** Without a falsifiable hypothesis and an "
            "analysable dataset, no confirmatory analysis is possible and none is reported.\n"
        )

    # -------------------------------------- 5. Evidence extraction and analysis
    out.append("## 5. Evidence Extraction and Analysis\n")
    out.append("### 5.1 Evidence extraction\n")
    extraction = literature.get("evidence_extraction") or []
    if extraction:
        out.append(
            table(
                ["Study", "Design", "Sample", "Main finding", "Effect size"],
                [
                    [
                        f"{e.get('title') or 'Untitled'} {cite(e)}".strip(),
                        (e.get("fields") or {}).get("study_design", {}).get("value") or "unavailable",
                        (e.get("fields") or {}).get("sample_size", {}).get("value") or "unavailable",
                        _excerpt((e.get("fields") or {}).get("main_findings", {}).get("value")) or "unavailable",
                        (e.get("fields") or {}).get("effect_sizes", {}).get("value") or "unavailable",
                    ]
                    for e in extraction
                ],
            )
        )
        out.append(next_table("Structured evidence extracted from the retained studies. Missing fields are marked unavailable rather than inferred."))
    else:
        out.append(
            "> **No evidence extraction records were produced.** Study-level fields (design, sample size, "
            "effect size) could not be extracted from the available metadata.\n"
        )
    out.append("### 5.2 Evidence synthesis\n")
    if evidence_synthesis:
        out.append(
            f"**Studies included:** {evidence_synthesis.get('included_studies', len(papers))}; "
            f"**certainty:** {evidence_synthesis.get('certainty', 'unassessed')}; "
            f"**synthesis type:** {evidence_synthesis.get('synthesis_type', 'narrative')}.\n"
        )
        for heading, key in [
            ("Consistent findings", "consistent_findings"),
            ("Conflicting findings", "conflicting_findings"),
            ("Methodological differences", "methodological_differences"),
            ("Evidence gaps", "evidence_gaps"),
        ]:
            if evidence_synthesis.get(key):
                out.append(f"**{heading}.**\n")
                out.append(_bullets(evidence_synthesis[key]))
        out.append(
            f"_{evidence_synthesis.get('causation_note', 'Associations do not establish causation.')}_ "
            f"{evidence_synthesis.get('meta_analysis_rationale', '')}\n"
        )
    else:
        out.append(
            "_No formal evidence synthesis was performed. Findings are reported study by study, without "
            "pooling or imputation._\n"
        )

    # --------------------------------------------- 6. Results and discussion
    out.append("## 6. Results and Discussion\n")
    out.append("### 6.1 Summary of evidence status\n")
    out.append(
        f"| Question | Status |\n|---|---|\n"
        f"| Literature evidence | {len(papers)} record(s) screened; {literature.get('primary_paper_count', len(papers))} retained as primary evidence |\n"
        f"| Primary data | {dataset_line.capitalize() if dataset_line else 'Unavailable'} |\n"
        f"| Statistical evaluation | {len(tests)} test(s) executed; evidence status **{strength}** |\n"
        f"| Critic review | {approval} |\n"
        f"| Quality rubric | {quality.get('overall', {}).get('level', 'unavailable')} "
        f"({quality.get('overall', {}).get('score', 'n/a')}/100) |\n"
    )
    out.append(next_table("Evidence status across the research stages."))
    sub = 2
    if tests:
        out.append("### 6.2 Statistical results\n")
        if experiment.get("summary"):
            out.append(f"{experiment['summary']}\n")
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
        out.append(next_table("Executed statistical tests with effect sizes and confidence intervals."))
        regression = experiment.get("regression") or {}
        if regression.get("coefficients"):
            sub += 1
            out.append(f"### 6.{sub} Regression model\n")
            out.append(
                f"{regression.get('method')} predicting `{regression.get('dependent_variable')}`: "
                f"R² = {regression.get('r_squared')}, adjusted R² = {regression.get('adjusted_r_squared')}, "
                f"F = {regression.get('f_statistic')}, p = {_fmt_p(regression.get('f_p_value'))}, "
                f"n = {regression.get('n')}.\n"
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
            out.append(next_table("Regression coefficients with standard errors and confidence intervals."))
            if regression.get("assumptions"):
                out.append(
                    "**Model diagnostics.** "
                    + "; ".join(f"{a['name']}: {a['detail']}" for a in regression["assumptions"])
                    + "\n"
                )
        if charts:
            sub += 1
            out.append(f"### 6.{sub} Figures\n")
            for offset, chart in enumerate(charts, start=len(figures) + 1):
                out.append(f"![{chart.get('alt_text') or chart.get('title')}](charts/{chart.get('filename')})\n")
                out.append(f"*Figure {offset}. {chart.get('title')} — {chart.get('description')}*\n")
        interpretations = [t.get("interpretation") for t in tests if t.get("interpretation")]
        if interpretations:
            sub += 1
            out.append(f"### 6.{sub} Interpretation\n")
            out.append(_bullets(interpretations))
        out.append(
            f"**Evidence status: {strength}.** Statistical association is reported where it was tested; "
            "causal claims are not supported by this design.\n"
        )
        if experiment.get("limitations"):
            out.append(_bullets(experiment["limitations"]))
    else:
        out.append("### 6.2 Statistical results\n")
        reason = experiment.get("reason") or (
            "No statistical test could be executed with the available evidence."
        )
        out.append(
            f"> **Experiment not executed.** {reason} No test statistics are reported or inferred, and "
            "no chart is drawn from absent data.\n"
        )
    out.append(f"### 6.{sub + 1} Discussion\n")
    out.append(experiment.get("discussion") or _default_discussion(literature, experiment, hypothesis))
    out.append("")
    out.append(
        "_All statements above are bounded by the retrieved evidence. Where literature was unavailable "
        "or the sample was small, the corresponding claim is explicitly marked as unsupported or "
        "inconclusive._\n"
    )

    # ------------------------------------------- 7. Limitations and gaps
    out.append("## 7. Limitations and Research Gaps\n")
    out.append("### 7.1 Limitations\n")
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
    out.append(_bullets(limitations))
    out.append("### 7.2 Research gaps\n")
    out.append(_bullets(literature.get("research_gaps") or []))

    # -------------------------------------- 8. Conclusion and future research
    out.append("## 8. Conclusion and Future Research\n")
    out.append("### 8.1 Conclusion\n")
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
    out.append("### 8.2 Future research recommendations\n")
    recommendations = list(critic.get("improvements") or [])
    recommendations.extend(literature.get("research_gaps") or [])
    if not recommendations:
        recommendations = [
            "Collect a larger, pre-registered sample that satisfies the assumptions of the chosen tests.",
            "Replicate the analysis on an independent dataset before drawing applied conclusions.",
        ]
    out.append(_bullets(list(dict.fromkeys(recommendations))))

    # ----------------------------------------------------------- 9. References
    out.append("## 9. References\n")
    if papers:
        reference_lines: list[str] = []
        for index, paper in enumerate(papers, start=1):
            identifier = paper.get("doi") or paper.get("source_url")
            target = _doi_url(paper.get("doi")) or paper.get("source_url")
            reference = (
                f"{index}. {paper.get('authors') or 'Authors unavailable'} ({_year(paper.get('publication_year'))}). "
                f"*{paper.get('title') or 'Untitled'}*. {paper.get('source_api') or 'index'}. "
            )
            reference += _link(identifier or "no identifier", target) if identifier else "no identifier"
            if paper.get("also_indexed_in"):
                reference += f" Also indexed in {', '.join(paper['also_indexed_in'])}."
            reference_lines.append(reference)
        out.append("\n".join(reference_lines) + "\n")
        out.append(
            "> References were generated directly from live bibliographic API responses. Missing metadata "
            "is marked as unavailable rather than filled in.\n"
        )
    else:
        out.append("_No references were retrieved; no citations are fabricated to fill this section._\n")

    # ---------------------------------------------------------- 10. Appendices
    out.append("## 10. Appendices\n")
    out.append("### 10.1 Appendix A — Research execution record\n")
    trace_rows = []
    for key, label in [
        ("research_plan", "Research design"),
        ("literature_results", "Literature review"),
        ("data_analysis_results", "Data analysis"),
        ("hypothesis_results", "Hypothesis generation"),
        ("experiment_results", "Statistical evaluation"),
        ("evidence_synthesis_results", "Evidence synthesis"),
        ("critic_feedback", "Critic review"),
    ]:
        value = state.get(key) or {}
        trace_rows.append(
            [
                label,
                _model_label(value.get("reasoning_engine") or value.get("engine") or engine),
                _date_time(value.get("completed_at") or value.get("retrieved_at") or value.get("generated_at")),
                _excerpt(value.get("summary") or "recorded", 110),
            ]
        )
    out.append(table(["Stage", "Reasoning engine", "Recorded at", "Artefact"], trace_rows))
    out.append(next_table("Stage-level execution record. This appendix holds the technical metadata that is deliberately excluded from the cover."))
    out.append(
        f"**Reasoning engine:** {engine} · **Model / provider:** {_model_label(meta.get('model'))} · "
        f"**Critic decision:** {approval} · **Revision cycles:** {meta.get('revision_count', 0)} · "
        f"**Generated (UTC):** {generated}\n"
    )
    if critic.get("approval_statuses"):
        out.append(
            "**Quality gates.** "
            + "; ".join(f"{name}: {status}" for name, status in critic["approval_statuses"].items())
            + ".\n"
        )
    if critic.get("blocking_issues"):
        out.append("**Open blocking issues.**\n")
        out.append(_bullets([issue.get("issue", "") for issue in critic["blocking_issues"]]))
    out.append(
        f"**Reproducibility.** Dataset checksums, statistical methods, parameters, provider/model "
        f"information and timestamps are stored with research record {state.get('research_id')}. "
        f"Critic decision recorded as `{critic.get('decision', 'pending')}` after "
        f"{state.get('revision_count', 0)} revision cycle(s).\n"
    )

    out.append("### 10.2 Appendix B — Publication abstracts\n")
    if papers:
        for index, paper in enumerate(papers, start=1):
            out.append(f"**B{index}. {paper.get('title') or 'Untitled'}**\n")
            out.append(
                f"{paper.get('authors') or 'Authors unavailable'} ({_year(paper.get('publication_year'))}). "
                f"{paper.get('source_api') or 'index'}. "
                + (_link(paper.get("doi"), _doi_url(paper.get("doi"))) if paper.get("doi") else "No DOI recorded.")
                + "\n"
            )
            out.append(
                f"{paper.get('abstract') or 'Abstract unavailable at the source. This record is cited at metadata level only.'}\n"
            )
    else:
        out.append("_No publication records were retrieved, so no abstracts are archived._\n")

    out.append("### 10.3 Appendix C — Dataset dictionary\n")
    any_schema = False
    for dataset in datasets:
        schema = (dataset.get("profile") or {}).get("schema") or []
        if not schema:
            continue
        any_schema = True
        out.append(f"**{dataset.get('filename', 'dataset')}**\n")
        out.append(
            table(
                ["Variable", "Type", "Non-null", "Unique", "Example"],
                [
                    [c["name"], c["dtype"], c["non_null"], c["unique"], ", ".join(c["sample"])[:80]]
                    for c in schema
                ],
            )
        )
    if not any_schema:
        out.append("_No dataset schema is available for this study._\n")

    out.append("### 10.4 Appendix D — Quality rubric\n")
    quality_lines = []
    for criterion in quality.get("criteria") or []:
        quality_lines.append(
            f"- **{criterion['label']}** — {criterion['score'] if criterion['score'] is not None else 'n/a'}/100 "
            f"({criterion['level']}): {criterion['explanation']}"
        )
    if quality_lines:
        out.append("\n".join(quality_lines) + "\n")
        out.append(f"_{quality.get('disclaimer', '')}_\n")
    else:
        out.append("_No quality assessment was recorded for this study._\n")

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


# ---------------------------------------------------------------------- PDF export


class _Heading(Paragraph):
    """Paragraph that also registers itself as a table-of-contents entry."""

    def __init__(self, text: str, style: ParagraphStyle, level: int, toc_text: str | None = None):
        super().__init__(text, style)
        self.level = level
        self.toc_text = toc_text or text


class _SectionMarker(Flowable):
    """Zero-size flowable that records the running section for page furniture."""

    def __init__(self, title: str):
        super().__init__()
        self.title = title

    def wrap(self, available_width, available_height):  # noqa: D401 - ReportLab API
        return (0, 0)

    def draw(self):
        canvas = self.canv
        canvas._section = self.title
        if getattr(canvas, "_flowables_on_page", 0) <= 2:
            canvas._header_section = self.title



class _ReportDoc(BaseDocTemplate):
    def afterFlowable(self, flowable):  # noqa: D401 - ReportLab API
        try:
            if not isinstance(flowable, (PageBreak, NextPageTemplate, Spacer)):
                self.canv._flowables_on_page = getattr(self.canv, "_flowables_on_page", 0) + 1
        except Exception:  # noqa: BLE001 - canvas bookkeeping must never break rendering
            pass
        if isinstance(flowable, _Heading) and flowable.level >= 0:
            self.notify("TOCEntry", (flowable.level, flowable.toc_text, self.page))


def _styles() -> dict[str, ParagraphStyle]:
    names = _font_names()
    return {
        "names": names,
        "cover_kicker": ParagraphStyle(
            "CoverKicker", fontName=names["sans-medium"], fontSize=7.8, leading=10,
            textColor=MUTED, charSpace=2.1,
        ),
        "cover_title": ParagraphStyle(
            "CoverTitle", fontName=names["serif-semibold"], fontSize=25, leading=31.5,
            textColor=INK, spaceAfter=14,
        ),
        "cover_question": ParagraphStyle(
            "CoverQuestion", fontName=names["serif-italic"], fontSize=12.5, leading=18,
            textColor="#3d4657", spaceBefore=6,
        ),
        "cover_label": ParagraphStyle(
            "CoverLabel", fontName=names["sans-medium"], fontSize=7.2, leading=9.6,
            textColor=MUTED, charSpace=0.6,
        ),
        "cover_value": ParagraphStyle(
            "CoverValue", fontName=names["sans"], fontSize=9, leading=12.5, textColor=INK,
        ),
        "h1": ParagraphStyle(
            "H1", fontName=names["serif-semibold"], fontSize=17, leading=21.5,
            textColor=INK, spaceBefore=4, spaceAfter=10, keepWithNext=1,
        ),
        "h2": ParagraphStyle(
            "H2", fontName=names["sans-semibold"], fontSize=12.4, leading=16,
            textColor=INK, spaceBefore=15, spaceAfter=7, keepWithNext=1,
        ),
        "h3": ParagraphStyle(
            "H3", fontName=names["sans-semibold"], fontSize=9.9, leading=13,
            textColor="#2b3547", spaceBefore=10, spaceAfter=4, keepWithNext=1,
        ),
        "h4": ParagraphStyle(
            "H4", fontName=names["sans-semibold"], fontSize=8.7, leading=11.5,
            textColor=MUTED, spaceBefore=8, spaceAfter=3, keepWithNext=1,
        ),
        "body": ParagraphStyle(
            "Body", fontName=names["serif"], fontSize=9.9, leading=14.6,
            textColor="#1e2635", alignment=TA_JUSTIFY, spaceAfter=6.5,
        ),
        "lede": ParagraphStyle(
            "Lede", fontName=names["serif"], fontSize=10.4, leading=15.4,
            textColor="#1e2635", alignment=TA_JUSTIFY, spaceAfter=8,
        ),
        "bullet": ParagraphStyle(
            "Bullet", fontName=names["serif"], fontSize=9.7, leading=13.8,
            textColor="#1e2635", leftIndent=13, bulletIndent=3, spaceAfter=2.6,
        ),
        "reference": ParagraphStyle(
            "Reference", fontName=names["serif"], fontSize=9.2, leading=13.2,
            textColor="#1e2635", leftIndent=16, firstLineIndent=-16, spaceAfter=5,
        ),
        "quote": ParagraphStyle(
            "Quote", fontName=names["serif-italic"], fontSize=9.1, leading=13.4,
            textColor="#3a4454", leftIndent=10, rightIndent=6, spaceBefore=2, spaceAfter=9,
            borderPadding=(4, 4, 4, 6), borderWidth=0, backColor=None,
        ),
        "caption": ParagraphStyle(
            "Caption", fontName=names["sans"], fontSize=7.8, leading=10.6,
            textColor=MUTED, spaceBefore=3, spaceAfter=10,
        ),
        "table_cell": ParagraphStyle(
            "TableCell", fontName=names["serif"], fontSize=7.9, leading=10.4, textColor="#222b3a",
        ),
        "table_head": ParagraphStyle(
            "TableHead", fontName=names["sans-semibold"], fontSize=7.4, leading=9.8,
            textColor="#3b4557",
        ),
        "table_label": ParagraphStyle(
            "TableLabel", fontName=names["sans-semibold"], fontSize=7.6, leading=10.2, textColor="#3b4557",
        ),
    }


def _inline(text: str, styles: dict[str, ParagraphStyle]) -> str:
    names = styles["names"]
    text = str(text or "").replace("\u00a0", " ")
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(
        r"\[([^\]]+)\]\((https?://[^)\s]+|mailto:[^)\s]+)\)",
        lambda m: f'<a href="{m.group(2)}" color="{ACCENT}"><u>{m.group(1)}</u></a>',
        text,
    )
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w*])__([^_]+)__(?![\w*])", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<i>\1</i>", text)
    text = re.sub(r"(?<![\w])_([^_\n]+)_(?![\w])", r"<i>\1</i>", text)
    text = re.sub(r"`([^`]+)`", lambda m: f'<font name="{names["sans"]}" size="8.4">{m.group(1)}</font>', text)
    return text


def _parse_blocks(markdown: str) -> list[dict[str, Any]]:
    lines = markdown.split("\n")
    blocks: list[dict[str, Any]] = []
    index = 0
    in_comment = False
    while index < len(lines):
        raw = lines[index]
        stripped = raw.strip()
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            index += 1
            continue
        if stripped.startswith("<!--"):
            if "-->" not in stripped:
                in_comment = True
            index += 1
            continue
        if not stripped:
            index += 1
            continue
        if stripped.startswith("|"):
            rows: list[list[str]] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                cells = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", cell or "") for cell in cells):
                    rows.append(cells)
                index += 1
            blocks.append({"kind": "table", "rows": rows})
            continue
        image = re.match(r"!\[([^\]]*)\]\((charts/[^)]+)\)", stripped)
        if image:
            blocks.append({"kind": "image", "alt": image.group(1), "src": image.group(2)})
            index += 1
            continue
        heading = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if heading:
            blocks.append({"kind": f"h{len(heading.group(1))}", "text": heading.group(2).strip()})
            index += 1
            continue
        if stripped.startswith("> "):
            parts: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("> "):
                parts.append(lines[index].strip()[2:])
                index += 1
            blocks.append({"kind": "quote", "text": " ".join(parts)})
            continue
        if stripped.startswith("- "):
            items: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("- "):
                items.append(lines[index].strip()[2:])
                index += 1
            blocks.append({"kind": "ul", "items": items})
            continue
        ordered = re.match(r"^\d+\.\s+", stripped)
        if ordered:
            items = []
            while index < len(lines) and re.match(r"^\d+\.\s+", lines[index].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[index].strip()))
                index += 1
            blocks.append({"kind": "ol", "items": items})
            continue
        paragraph_lines = [stripped]
        index += 1
        while index < len(lines):
            candidate = lines[index].strip()
            if not candidate or candidate.startswith(("#", "- ", "> ", "|", "![", "<!--")):
                break
            if re.match(r"^\d+\.\s+", candidate):
                break
            paragraph_lines.append(candidate)
            index += 1
        blocks.append({"kind": "p", "text": " ".join(paragraph_lines)})
    return blocks


def _column_widths(rows: list[list[str]], available: float) -> list[float]:
    """Allocate widths by content volume while protecting narrow key columns."""
    columns = max(len(row) for row in rows)
    weights: list[float] = []
    for column in range(columns):
        longest = max((len(row[column]) for row in rows if column < len(row)), default=4)
        weights.append(max(9.0, min(float(longest), 54.0)))
    minimum = 2.4 * cm if columns <= 2 else 2.2 * cm
    total = sum(weights)
    widths = [max(minimum, available * weight / total) for weight in weights]
    excess = sum(widths) - available
    if excess > 0:
        slack = [max(0.0, width - minimum) for width in widths]
        total_slack = sum(slack) or 1.0
        widths = [width - excess * (share / total_slack) for width, share in zip(widths, slack)]
    deficit = available - sum(widths)
    if deficit > 0:
        widths = [width + deficit * (width / sum(widths)) for width in widths]
    return widths


def _render_table(block: dict[str, Any], styles: dict[str, ParagraphStyle], available: float) -> list[Any]:
    rows = [row for row in block.get("rows") or [] if row]
    if not rows:
        return []
    header, body = rows[0], rows[1:]
    two_column_summary = len(header) == 2 and len(body) >= 3 and (
        header[0].strip().lower() in {"field", "element", "question", "aspect"}
        or header[1].strip().lower() in {"summary", "detail"}
    )
    data: list[list[Any]] = []
    for row_index, row in enumerate(rows):
        rendered = []
        for cell_index, cell in enumerate(row):
            style = styles["table_head"] if row_index == 0 else (
                styles["table_label"] if two_column_summary and cell_index == 0 else styles["table_cell"]
            )
            rendered.append(Paragraph(_inline(cell, styles), style))
        data.append(rendered)
    widths = _column_widths(rows, available)
    flow = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    commands: list[tuple] = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4.4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.4),
        ("LINEBELOW", (0, 0), (-1, 0), 0.7, colors.HexColor(INK)),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor("#e6e8ee")),
        ("LINEABOVE", (0, 0), (-1, 0), 0.3, colors.HexColor(RULE)),
    ]
    if two_column_summary:
        commands.extend(
            [
                ("BACKGROUND", (0, 1), (0, -1), colors.HexColor(PALE)),
                ("LEFTPADDING", (0, 1), (0, -1), 6),
            ]
        )
    flow.setStyle(TableStyle(commands))
    # Long tables must be allowed to continue across pages with a repeated header.
    return [flow, Spacer(1, 4)]


def _cover(meta: dict[str, Any], styles: dict[str, ParagraphStyle]) -> list[Any]:
    width = A4[0] - 4 * cm
    provisional = str(meta.get("approval_status") or "").lower() != "approved"
    story: list[Any] = [
        Spacer(1, 2.6 * cm),
        Paragraph("APERTURE · SCIENTIFIC RESEARCH PLATFORM", styles["cover_kicker"]),
        Spacer(1, 0.5 * cm),
        Table([[""]], colWidths=[width], rowHeights=[0.02 * cm],
              style=TableStyle([("LINEABOVE", (0, 1), (-1, 1), 0.8, colors.HexColor(INK))])),
        Spacer(1, 1.1 * cm),
        Paragraph(_inline(str(meta.get("title") or "Untitled research"), styles), styles["cover_title"]),
        Paragraph(
            _inline(
                f"{meta.get('domain') or 'General science'} · Automated research report", styles
            ),
            styles["cover_label"],
        ),
        Spacer(1, 0.5 * cm),
        Paragraph(_inline(str(meta.get("research_question") or ""), styles), styles["cover_question"]),
        Spacer(1, 2.2 * cm),
    ]
    rows = [
        ("Research ID", f"R-{int(meta.get('research_id') or 0):03d}"),
        ("Domain", str(meta.get("domain") or "Unspecified")),
        ("Generated", _date_long(meta.get("generated_at"))),
        ("Report status", "Approved" if not provisional else "Provisional — awaiting approval"),
        ("Authoring system", "Aperture multi-agent research workflow"),
    ]
    meta_table = Table(
        [[Paragraph(label.upper(), styles["cover_label"]), Paragraph(_inline(value, styles), styles["cover_value"])] for label, value in rows],
        colWidths=[4.1 * cm, width - 4.1 * cm],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 5.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
                ("LINEBELOW", (0, 0), (-1, -2), 0.3, colors.HexColor("#e6e8ee")),
                ("LINEBELOW", (0, -1), (-1, -1), 0.35, colors.HexColor(RULE)),
                ("TEXTCOLOR", (1, 3), (1, 3), colors.HexColor(PROVISIONAL if provisional else ACCENT)),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 0.7 * cm))
    if provisional:
        story.append(
            Paragraph(
                _inline(
                    "**Provisional report.** The automated critic did not approve this report. "
                    "Treat all conclusions as pending human review.",
                    styles,
                ),
                ParagraphStyle(
                    "ProvNotice", fontName=styles["names"]["sans"], fontSize=8, leading=11.2,
                    textColor=colors.HexColor(PROVISIONAL), backColor=colors.HexColor("#faf3ee"),
                    borderPadding=(5, 6, 5, 6), spaceBefore=2,
                ),
            )
        )
    story.append(Spacer(1, 0.5 * cm))
    story.append(
        Paragraph(
            _inline(
                "This document was assembled automatically from recorded research artefacts. "
                "Citations come from live bibliographic APIs and statistics are computed directly "
                "from the supplied data. Correlation does not establish causation.",
                styles,
            ),
            ParagraphStyle(
                "CoverNote", fontName=styles["names"]["sans"], fontSize=7.6, leading=10.8,
                textColor=MUTED,
            ),
        )
    )
    story.append(PageBreak())
    return story


def _toc_styles(styles: dict[str, ParagraphStyle]) -> list[ParagraphStyle]:
    names = styles["names"]
    return [
        ParagraphStyle(
            "TOC0", fontName=names["sans-semibold"], fontSize=9, leading=15.5,
            textColor=INK, leftIndent=0, firstLineIndent=0, spaceBefore=4,
        ),
        ParagraphStyle(
            "TOC1", fontName=names["sans"], fontSize=8.4, leading=13.5,
            textColor="#4a5464", leftIndent=14, firstLineIndent=0,
        ),
    ]


class _NumberedCanvas:
    """Factory returning a canvas that stamps running heads, feet and page totals."""

    @staticmethod
    def make(meta: dict[str, Any]):
        from reportlab.pdfgen import canvas as pdfcanvas

        class NumberedCanvas(pdfcanvas.Canvas):
            def __init__(self, *args, **kwargs):
                pdfcanvas.Canvas.__init__(self, *args, **kwargs)
                self._saved_page_states = []
                self._section = "Executive Summary"
                self._header_section = "Executive Summary"
                self._flowables_on_page = 0

            def _startPage(self):
                self._flowables_on_page = 0
                pdfcanvas.Canvas._startPage(self)
                self._header_section = self._section

            def showPage(self):
                self._saved_page_states.append(dict(self.__dict__))
                self._startPage()

            def save(self):
                total = len(self._saved_page_states)
                for state in self._saved_page_states:
                    self.__dict__.update(state)
                    if self._pageNumber > 1:
                        self._furniture(total)
                    pdfcanvas.Canvas.showPage(self)
                pdfcanvas.Canvas.save(self)

            def _furniture(self, total):
                self.saveState()
                left = 2.0 * cm
                right = A4[0] - 2.0 * cm
                top = A4[1] - 1.35 * cm
                bottom = 1.25 * cm
                self.setStrokeColor(colors.HexColor(RULE))
                self.setLineWidth(0.4)
                self.line(left, top - 0.16 * cm, right, top - 0.16 * cm)
                self.setFont("Inter", 7.1)
                self.setFillColor(colors.HexColor(MUTED))
                self.drawString(left, top, str(meta.get("short_title") or meta.get("title") or "")[:64])
                section = (self._header_section or self._section or "").strip()
                self.drawRightString(right, top, section[:64])
                self.line(left, bottom + 0.28 * cm, right, bottom + 0.28 * cm)
                self.drawString(left, bottom, "Aperture Scientific Research Platform")
                self.drawRightString(right, bottom, f"{self._pageNumber} / {total}")
                if str(meta.get("approval_status") or "").lower() != "approved":
                    self.setFont("Inter", 6.8)
                    self.setFillColor(colors.HexColor(PROVISIONAL))
                    self.drawCentredString(A4[0] / 2, bottom, "Provisional")
                self.restoreState()

        return NumberedCanvas


def markdown_to_pdf(
    markdown: str,
    out_path: Path,
    *,
    meta: dict[str, Any],
    charts: list[dict[str, Any]] | None = None,
    title: str | None = None,
    research_id: int | None = None,
) -> Path:
    styles = _styles()
    names = styles["names"]
    available = A4[0] - 4 * cm
    meta = {**meta, "title": title or meta.get("title") or "Untitled research"}
    if len(str(meta.get("title"))) > 64:
        meta.setdefault("short_title", str(meta["title"])[:64].rstrip() + "…")

    blocks = _parse_blocks(markdown)
    # Markdown carries the cover block before this marker; the PDF cover is drawn
    # from structured metadata so typography and spacing stay controlled.
    body = [block for block in blocks if not (block.get("kind") == "p" and block.get("text") == "")]
    body = [block for block in body if block.get("kind") != "h1"]
    # Drop the front-matter paragraph (metadata lines) that precedes the first H2.
    while body and body[0].get("kind") != "h2":
        body.pop(0)

    figures = {str(chart.get("filename")): chart.get("path") for chart in (charts or []) if chart.get("path")}
    if research_id is not None:
        directory = chart_dir(research_id)
        for item in directory.glob("*.png"):
            figures.setdefault(item.name, str(item))

    toc = TableOfContents()
    toc.levelStyles = _toc_styles(styles)
    toc.dotsMinLevel = 0

    story: list[Any] = _cover(meta, styles)
    story.append(NextPageTemplate("body"))

    exec_blocks: list[dict[str, Any]] = []
    if body and body[0].get("kind") == "h2" and "executive" in body[0]["text"].lower():
        exec_blocks.append(body.pop(0))
        while body and body[0].get("kind") != "h2":
            exec_blocks.append(body.pop(0))

    for block in exec_blocks:
        kind = block["kind"]
        if kind == "h2":
            story.append(_Heading("Executive Summary", styles["h1"], 0))
            story.append(_SectionMarker("Executive Summary"))
        elif kind == "table":
            story.extend(_render_table(block, styles, available))
        elif kind == "p":
            story.append(Paragraph(_inline(block["text"], styles), styles["lede"]))
        elif kind == "ul":
            for item in block["items"]:
                story.append(Paragraph(_inline(item, styles), styles["bullet"], bulletText="•"))
    story.append(PageBreak())

    story.append(_SectionMarker("Contents"))
    story.append(_Heading("Contents", styles["h1"], -1, toc_text="Contents"))
    story.append(Spacer(1, 4))
    story.append(toc)
    story.append(PageBreak())

    index = 0
    while index < len(body):
        block = body[index]
        kind = block["kind"]
        if kind == "h1":
            index += 1
            continue
        if kind == "h2":
            text = block["text"]
            chapter_title = re.sub(r"^\d+\.\s*", "", text)
            if re.match(r"^(9|10)\.\s", text):
                story.append(PageBreak())
            story.append(_SectionMarker(chapter_title))
            story.append(_Heading(_inline(text, styles), styles["h2"], 0, toc_text=text))
            index += 1
            continue
        if kind == "h3":
            text = block["text"]
            story.append(_Heading(_inline(text, styles), styles["h3"], 1, toc_text=text))
            index += 1
            continue
        if kind == "h4":
            story.append(Paragraph(_inline(block["text"], styles), styles["h4"]))
            index += 1
            continue
        if kind == "table":
            story.extend(_render_table(block, styles, available))
            index += 1
            continue
        if kind == "p":
            text = block["text"]
            if re.match(r"^\*(Table|Figure)\s+\d+\.", text):
                story.append(Paragraph(_inline(text, styles), styles["caption"]))
            else:
                story.append(Paragraph(_inline(text, styles), styles["body"]))
            index += 1
            continue
        if kind == "ul":
            for item in block["items"]:
                story.append(Paragraph(_inline(item, styles), styles["bullet"], bulletText="•"))
            story.append(Spacer(1, 3))
            index += 1
            continue
        if kind == "ol":
            for number, item in enumerate(block["items"], start=1):
                story.append(
                    Paragraph(f"{number}.&nbsp;&nbsp;{_inline(item, styles)}", styles["reference"])
                )
            story.append(Spacer(1, 4))
            index += 1
            continue
        if kind == "quote":
            story.append(
                Table(
                    [[Paragraph(_inline(block["text"], styles), styles["quote"])]],
                    colWidths=[available],
                    style=TableStyle(
                        [
                            ("LINEBEFORE", (0, 0), (0, 0), 1.6, colors.HexColor(ACCENT)),
                            ("LEFTPADDING", (0, 0), (-1, -1), 8),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                            ("TOPPADDING", (0, 0), (-1, -1), 3),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                        ]
                    ),
                )
            )
            index += 1
            continue
        if kind == "image":
            filename = block["src"].replace("charts/", "")
            path = figures.get(filename)
            if path and Path(path).exists():
                try:
                    width, height = ImageReader(path).getSize()
                    target_width = available
                    target_height = target_width * height / width
                    max_height = 12.5 * cm
                    if target_height > max_height:
                        target_height = max_height
                        target_width = target_height * width / height
                    story.append(KeepTogether([Image(path, width=target_width, height=target_height)]))
                except Exception:  # noqa: BLE001
                    story.append(Paragraph("[figure could not be embedded]", styles["caption"]))
            else:
                story.append(Paragraph("[figure unavailable]", styles["caption"]))
            index += 1
            continue
        index += 1

    frame = Frame(2.0 * cm, 1.9 * cm, available, A4[1] - 4.1 * cm, id="body", showBoundary=0)
    document = _ReportDoc(
        str(out_path),
        pagesize=A4,
        leftMargin=2.0 * cm,
        rightMargin=2.0 * cm,
        topMargin=2.0 * cm,
        bottomMargin=1.9 * cm,
        title=meta["title"],
        author="Aperture Scientific Research Platform",
        subject=str(meta.get("research_question", ""))[:200],
        creator="Aperture report engine",
    )
    document.addPageTemplates(
        [
            PageTemplate(id="cover", frames=[Frame(2.0 * cm, 1.9 * cm, available, A4[1] - 3.4 * cm, id="cover")]),
            PageTemplate(id="body", frames=[frame]),
        ]
    )
    document.multiBuild(
        story,
        canvasmaker=_NumberedCanvas.make(meta),
        maxPasses=12,
    )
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

    figures = render_report_figures(state, research_id)
    charts = list((state.get("experiment_results") or {}).get("charts") or []) + figures

    pdf_path = directory / "research_report.pdf"
    markdown_to_pdf(
        markdown,
        pdf_path,
        meta={
            **meta,
            "research_id": research_id,
            "title": title,
            "domain": state.get("research_domain") or (state.get("research_plan") or {}).get("domain"),
        },
        charts=charts,
        title=title,
        research_id=research_id,
    )
    return {
        "markdown_path": str(markdown_path),
        "pdf_path": str(pdf_path),
        "markdown_bytes": markdown_path.stat().st_size,
        "pdf_bytes": pdf_path.stat().st_size,
        "word_count": len(re.findall(r"\S+", markdown)),
    }
