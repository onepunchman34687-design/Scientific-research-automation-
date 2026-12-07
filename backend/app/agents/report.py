"""Agent 7 - Report Generation: traceable Markdown report plus PDF export."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from .base import AgentContext, AgentResult, BaseAgent, iso_now
from ..models import ResearchReport
from ..services.quality import assess
from ..services.reporting import build_markdown, write_report_files


class ReportAgent(BaseAgent):
    name = "report"
    tools = ["Markdown assembly", "ReportLab", "quality rubric"]

    def execute(self, state: dict[str, Any], ctx: AgentContext) -> AgentResult:
        ctx.check_cancelled()
        quality = state.get("quality_assessment") or assess(
            {**state, "model_info": ctx.llm.model_info()}
        )
        critic = state.get("critic_feedback") or {}
        plan = state.get("research_plan") or {}
        title = plan.get("research_title") or state.get("research_title") or "Untitled research"
        forced = bool(state.get("forced_report")) or critic.get("decision") != "approved"

        generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        meta = {
            "research_id": state.get("research_id") or ctx.project.id,
            "research_question": state.get("research_question", ""),
            "generated_at": generated_at,
            "engine": state.get("engine") or ctx.llm.last_engine or ctx.llm.engine_label,
            "model": ctx.llm.model if ctx.llm.available else "not used (rule-based reasoning)",
            "approval_status": critic.get("approval_status") or state.get("approval_status") or "pending",
            "revision_count": state.get("revision_count", 0),
        }

        markdown = build_markdown(state, meta)
        if forced:
            warning = (
                "> **Review notice.** This report was generated without critic approval. "
                f"Critic decision: `{critic.get('decision', 'unknown')}`. "
                f"Open issues: {'; '.join(issue.get('issue', '') for issue in critic.get('blocking_issues') or []) or 'see Appendix A'}. "
                "Treat every conclusion below as provisional and requiring human review.\n"
            )
            markdown = markdown.replace("> **Scientific integrity notice.**", warning + "\n> **Scientific integrity notice.**", 1)

        files = write_report_files(
            state,
            ctx.project.id,
            markdown,
            meta=meta,
            title=title,
        )

        existing = (
            ctx.db.query(ResearchReport)
            .filter(ResearchReport.research_id == ctx.project.id)
            .one_or_none()
        )
        if existing:
            existing.report_content = markdown
            existing.pdf_path = files["pdf_path"]
            existing.markdown_path = files["markdown_path"]
            existing.generated_at = datetime.now(timezone.utc)
        else:
            ctx.db.add(
                ResearchReport(
                    research_id=ctx.project.id,
                    report_content=markdown,
                    pdf_path=files["pdf_path"],
                    markdown_path=files["markdown_path"],
                )
            )

        ctx.project.quality_json = quality
        ctx.project.approval_status = critic.get("approval_status") or "completed"
        ctx.project.model_info = ctx.llm.model_info()
        ctx.db.flush()

        sections = [
            {"title": heading.strip(), "anchor": re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")}
            for heading in re.findall(r"^## (.+)$", markdown, re.M)
        ]

        final_report = {
            "research_id": ctx.project.id,
            "title": title,
            "markdown": markdown,
            "sections": sections,
            "generated_at": generated_at,
            "pdf_path": files["pdf_path"],
            "markdown_path": files["markdown_path"],
            "pdf_bytes": files["pdf_bytes"],
            "markdown_bytes": files["markdown_bytes"],
            "word_count": files["word_count"],
            "quality": quality,
            "critic_decision": critic.get("decision"),
            "forced": forced,
            "reasoning_engine": meta["engine"],
        }

        summary = (
            f"Generated a {files['word_count']}-word report with {len(sections)} sections and exported "
            f"PDF ({files['pdf_bytes'] // 1024} KiB) and Markdown."
            + (" Flagged as not approved by the critic." if forced else " Critic-approved.")
        )
        ctx.log(summary, agent=self.name, event_type="report_generated")
        return AgentResult(
            updates={"final_report": final_report, "quality_assessment": quality},
            summary=summary,
            tools_used=list(self.tools),
        )
