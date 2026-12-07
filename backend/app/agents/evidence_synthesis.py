"""Agent: Evidence Synthesis - compare findings across studies, identify consistency/conflicts, gaps, certainty."""
from __future__ import annotations

from typing import Any

from .base import AgentContext, AgentResult, BaseAgent, iso_now


class EvidenceSynthesisAgent(BaseAgent):
    name = "evidence_synthesis"
    tools = ["evidence comparison", "conflict detection", "gap analysis", "LLM (optional)"]

    def execute(self, state: dict[str, Any], ctx: AgentContext) -> AgentResult:
        ctx.check_cancelled()
        literature = state.get("literature_results") or {}
        experiment = state.get("experiment_results") or {}
        hypothesis = state.get("hypothesis_results") or {}
        papers = literature.get("papers") or []
        primary = literature.get("primary_papers") or [p for p in papers if p.get("relevance_tier") in ("highly relevant", "moderately relevant")]
        synthesis = literature.get("evidence_synthesis") or {}

        # Build a structured synthesis.
        consistent: list[str] = []
        conflicting: list[str] = list(literature.get("conflicting_findings") or [])
        gaps: list[str] = list(literature.get("research_gaps") or [])
        method_diffs: list[str] = []

        study_types = synthesis.get("study_type_distribution") or {}
        if study_types:
            method_diffs.append(f"Study designs represented: {', '.join(f'{k} ({v})' for k, v in study_types.items())}.")

        years = [p.get("publication_year") for p in primary if p.get("publication_year")]
        if years:
            method_diffs.append(f"Publication years range from {min(years)} to {max(years)}.")

        abstract_missing = sum(1 for p in primary if not p.get("abstract"))
        if abstract_missing:
            gaps.append(f"{abstract_missing} of {len(primary)} included records lacked abstracts.")

        # Experiment status.
        has_data = bool(experiment.get("tests") or experiment.get("descriptive_statistics"))
        if has_data:
            consistent.append("Primary dataset analysis produced quantitative results (see Statistical analysis section).")
        else:
            gaps.append("No primary dataset was available; no original statistical experiment was performed.")

        # Hypothesis status.
        hypotheses = hypothesis.get("hypotheses") or []
        if hypotheses:
            consistent.append(f"{len(hypotheses)} testable hypotheses were formulated; their status is reported separately.")

        # Certainty.
        n = len(primary)
        if n >= 5 and abstract_missing == 0:
            certainty = "moderate"
        elif n >= 3:
            certainty = "low to moderate"
        else:
            certainty = "low"

        meta_analysis_possible = False
        meta_reason = "Insufficient comparable effect sizes extracted from abstracts; a transparent narrative synthesis is reported instead."
        extracted = literature.get("evidence_extraction") or []
        effect_count = sum(1 for e in extracted if (e.get("fields", {}).get("effect_sizes", {}).get("value")))
        if effect_count >= 3:
            meta_analysis_possible = True
            meta_reason = f"{effect_count} effect sizes were extracted; a limited quantitative synthesis may be feasible but was not executed as a full meta-analysis."

        synthesis_result = {
            "included_studies": n,
            "excluded_studies": len(papers) - n,
            "consistent_findings": consistent if consistent else ["No consistent findings could be established from the available evidence."],
            "conflicting_findings": conflicting,
            "methodological_differences": method_diffs,
            "evidence_gaps": list(dict.fromkeys(gaps))[:8],
            "certainty": certainty,
            "synthesis_type": "meta-analysis" if meta_analysis_possible else "narrative",
            "meta_analysis_performed": False,
            "meta_analysis_rationale": meta_reason,
            "causation_note": "Associations reported in observational studies do not establish causation.",
            "completed_at": iso_now(),
        }

        engine = "deterministic-rules"
        summary = (
            f"Synthesised evidence from {n} included studies (certainty: {certainty}; "
            f"type: {synthesis_result['synthesis_type']})."
        )
        ctx.log(summary, agent=self.name, event_type="evidence_synthesis_complete")
        return AgentResult(
            updates={"evidence_synthesis_results": synthesis_result, "engine": engine},
            summary=summary,
            tools_used=list(self.tools),
        )
