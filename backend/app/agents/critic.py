"""Agent 6 - Critic: independent, rule-driven scientific review and approval gate."""
from __future__ import annotations

import re
from typing import Any

from .base import AgentContext, AgentResult, BaseAgent, iso_now
from ..services.quality import assess

CAUSAL_PATTERNS = [
    r"\bproves?\b", r"\bproven\b", r"\bcauses?\b", r"\bcaused by\b", r"\bdemonstrates? that\b",
    r"\bconfirms? that\b", r"\bwill lead to\b", r"\bguarantees?\b", r"\bincreases? (?:the )?(?:risk|chance) by\b",
]
REVISION_PRIORITY = ["data_analysis", "experiment", "hypothesis_generation", "literature_review", "research_lead"]


class CriticAgent(BaseAgent):
    name = "critic"
    tools = ["assumption audit", "claim scanner", "evidence completeness checks", "quality rubric"]

    def execute(self, state: dict[str, Any], ctx: AgentContext) -> AgentResult:
        ctx.check_cancelled()
        plan = state.get("research_plan") or {}
        literature = state.get("literature_results") or {}
        analysis = state.get("data_analysis_results") or {}
        hypothesis = state.get("hypothesis_results") or {}
        experiment = state.get("experiment_results") or {}
        max_cycles = ctx.settings.max_revision_cycles
        revision_count = int(state.get("revision_count") or 0)

        blocking: list[dict[str, Any]] = []
        warnings: list[str] = []
        errors_found: list[str] = []
        unsupported: list[str] = []

        papers = literature.get("papers") or []
        profile = analysis.get("profile") or {}
        primary = hypothesis.get("primary_hypothesis") or {}
        tests = experiment.get("tests") or []
        has_dataset = bool(analysis.get("datasets"))
        sources_available = literature.get("sources_available") or []

        # --- methodology -----------------------------------------------------
        if not plan.get("objectives"):
            blocking.append({"target": "research_lead", "issue": "The research plan contains no objectives."})
        if not (plan.get("research_methodology") or plan.get("methodology_proposal")):
            blocking.append({"target": "research_lead", "issue": "No methodology was declared in the plan."})
        methodology_evaluation = (
            f"The declared design is {'quantitative secondary analysis' if has_dataset else 'literature synthesis'}. "
            "Method choice follows variable types rather than convenience, and effect sizes with confidence intervals "
            "are required. "
            + (
                "Because the design is observational, causal identification is not attempted and this is stated explicitly."
                if has_dataset
                else "Without primary data the design cannot produce empirical evidence, and the report must not imply that it does."
            )
        )

        # --- literature ------------------------------------------------------
        if not papers:
            if sources_available:
                blocking.append(
                    {
                        "target": "literature_review",
                        "issue": "No literature records were retrieved even though at least one index responded; retrieval should be retried.",
                    }
                )
            else:
                warnings.append("No bibliographic index responded; the literature basis is unavailable and cannot be improved by retrying.")
        elif len(papers) < 3:
            warnings.append(f"Only {len(papers)} unique publications were retrieved.")

        # --- hypothesis ------------------------------------------------------
        if not primary.get("hypothesis") and not primary.get("statement"):
            blocking.append({"target": "hypothesis_generation", "issue": "No primary hypothesis was produced."})
        if primary.get("statement") and not (primary.get("null_hypothesis") and primary.get("alternative_hypothesis")):
            blocking.append(
                {
                    "target": "hypothesis_generation",
                    "issue": "The primary hypothesis lacks an explicit null or alternative statement.",
                }
            )
        if has_dataset and not primary.get("dependent_variable"):
            blocking.append(
                {
                    "target": "hypothesis_generation",
                    "issue": "A dataset is available but no testable dependent variable was identified.",
                }
            )

        # --- data ------------------------------------------------------------
        if has_dataset:
            if analysis.get("errors"):
                for error in analysis["errors"]:
                    errors_found.append(f"Data analysis error: {error.get('message')}")
                blocking.append(
                    {"target": "data_analysis", "issue": "The dataset could not be fully analysed; see recorded errors."}
                )
            completeness = float(profile.get("completeness_pct") or 0)
            if completeness < 70:
                warnings.append(f"Cell completeness is only {completeness}% before cleaning.")
            if (profile.get("record_count") or 0) < 30:
                warnings.append(
                    f"Sample size is {profile.get('record_count')} records, which limits statistical power."
                )

        # --- experiment ------------------------------------------------------
        if has_dataset and not tests:
            reason = experiment.get("reason") or "No statistical test was executed."
            blocking.append(
                {
                    "target": "experiment",
                    "issue": f"A dataset is available but no test result exists ({reason})",
                }
            )
        assumption_failures = [
            f"{test.get('method')}: {assumption.get('name')} - {assumption.get('detail')}"
            for test in tests
            for assumption in (test.get("assumptions") or [])
            if assumption.get("passed") is False
        ]
        if assumption_failures:
            warnings.extend(assumption_failures)

        # --- claim scanning --------------------------------------------------
        scanned_texts = [
            ("experiment summary", experiment.get("summary") or ""),
            ("experiment discussion", experiment.get("discussion") or ""),
            ("hypothesis justification", primary.get("justification") or ""),
            ("literature summary", literature.get("summary") or ""),
        ]
        for label, text in scanned_texts:
            for pattern in CAUSAL_PATTERNS:
                match = re.search(pattern, text, re.I)
                if match:
                    unsupported.append(
                        f"Causal language detected in {label}: '{match.group(0)}'. The design supports association only."
                    )
                    break
        if unsupported:
            blocking.append(
                {
                    "target": "experiment",
                    "issue": "Unsupported causal language must be removed before reporting.",
                }
            )

        # --- statistical reliability ----------------------------------------
        if tests:
            without_effect = [t.get("method") for t in tests if not t.get("effect_size")]
            if without_effect:
                warnings.append(f"Effect sizes missing for: {', '.join(without_effect)}.")
            statistical_reliability = (
                f"{len(tests)} test(s) executed; "
                f"{sum(1 for t in tests if t.get('effect_size'))} report an effect size and "
                f"{sum(1 for t in tests if t.get('confidence_interval'))} report a confidence interval. "
                + (f"{len(assumption_failures)} assumption violation(s) flagged. " if assumption_failures else "")
                + (
                    "Holm-adjusted p-values control family-wise error across the executed tests."
                    if experiment.get("multiple_comparisons")
                    else "A single inferential family was executed."
                )
            )
        else:
            statistical_reliability = "No statistical test was executed; reliability is unassessed."

        evidence_quality = (
            f"{len(papers)} literature record(s) from {len(sources_available)} index(es)"
            + (f"; primary dataset with {profile.get('record_count')} records" if has_dataset else "; no primary dataset")
            + "."
        )

        quality = assess({**state, "model_info": ctx.llm.model_info()})
        state_quality = quality

        if not papers and not has_dataset:
            decision = "revision_required"
            approval_status = "rejected_insufficient_evidence"
            target = None
            blocking = [
                {
                    "target": None,
                    "issue": "Neither literature nor data could be obtained, so there is no evidence to approve.",
                }
            ]
        elif blocking and revision_count < max_cycles:
            decision = "revision_required"
            approval_status = "revision_required"
            target = self._pick_target(blocking, state)
        elif blocking:
            decision = "revision_required"
            approval_status = "max_revisions_reached"
            target = None
            warnings.append(
                f"Revision limit ({max_cycles}) reached with unresolved issues; the report is generated with an "
                "explicit non-approval notice for human review."
            )
        else:
            decision = "approved"
            approval_status = "approved"
            target = None

        limitations = [
            "Observational design: associations are not causal effects.",
            "Automated retrieval cannot substitute for a full systematic review with PRISMA screening.",
        ]
        if not papers:
            limitations.append("No bibliographic records were available.")
        if not has_dataset:
            limitations.append("No primary dataset was analysed; empirical claims are unavailable.")
        if assumption_failures:
            limitations.append("Some statistical assumptions were violated; interpret p-values cautiously.")
        if int(profile.get("record_count") or 0) < 30 and has_dataset:
            limitations.append("Small sample limits statistical power and generalisability.")

        improvements = [
            "Pre-register hypotheses and the analysis plan before data collection.",
            "Increase sample size and report a power analysis for the primary test.",
            "Collect covariates to adjust for confounding in a multivariable model.",
            "Replicate the analysis on an independent dataset.",
        ]
        if not papers:
            improvements.insert(0, "Re-run retrieval when bibliographic APIs are reachable, or supply a reference list.")
        if not has_dataset:
            improvements.insert(0, "Supply a dataset so the hypotheses can be tested statistically.")

        engine = "deterministic-rules"
        if ctx.llm.available:
            narrative, engine = self._narrative(
                ctx,
                system=(
                    "You are a strict, independent scientific reviewer. The approval decision is made by "
                    "deterministic rules and must not be overridden. Write only the review prose."
                ),
                prompt=(
                    f"Research question: {state.get('research_question')}\n"
                    f"Plan objectives: {plan.get('objectives')}\nMethodology: {plan.get('research_methodology')}\n"
                    f"Literature count: {len(papers)}\nDataset profile: rows={profile.get('record_count')}, completeness={profile.get('completeness_pct')}\n"
                    f"Tests: {[{k: t.get(k) for k in ('method','p_value','significant','effect_size','confidence_interval')} for t in tests]}\n"
                    f"Flagged issues: {[b['issue'] for b in blocking]}\n"
                    f"Rule decision: {decision} (target: {target})\n\n"
                    "Return JSON: {methodology_evaluation: string, evidence_quality: string, statistical_reliability: "
                    "string, improvements: array of strings}. Do not contradict the rule decision."
                ),
                json_mode=True,
            )
            if isinstance(narrative, dict):
                for key, attribute in (
                    ("methodology_evaluation", "methodology_evaluation"),
                    ("evidence_quality", "evidence_quality"),
                    ("statistical_reliability", "statistical_reliability"),
                ):
                    value = narrative.get(key)
                    if isinstance(value, str) and len(value) > 40:
                        if attribute == "methodology_evaluation":
                            methodology_evaluation = value.strip()
                        elif attribute == "evidence_quality":
                            evidence_quality = value.strip()
                        else:
                            statistical_reliability = value.strip()
                extra = narrative.get("improvements")
                if isinstance(extra, list):
                    improvements = list(dict.fromkeys([str(i).strip() for i in extra if str(i).strip()] + improvements))[:8]

        cycles_used = revision_count + 1 if (decision == "revision_required" and target) else revision_count
        forced_report = decision != "approved" and not (
            decision == "revision_required" and target and revision_count < max_cycles
        )
        revision_history = list(state.get("revision_history") or [])
        if decision == "revision_required" and target:
            revision_history.append(
                {
                    "cycle": cycles_used,
                    "target": target,
                    "issues": [issue.get("issue") for issue in blocking],
                    "at": iso_now(),
                }
            )

        feedback = {
            "decision": decision,
            "approval_status": approval_status,
            "methodology_evaluation": methodology_evaluation,
            "evidence_quality": evidence_quality,
            "statistical_reliability": statistical_reliability,
            "identified_errors": list(dict.fromkeys(errors_found)) or [],
            "unsupported_claims": list(dict.fromkeys(unsupported)),
            "blocking_issues": blocking,
            "limitations": list(dict.fromkeys(limitations)),
            "improvements": improvements,
            "revision_target": target,
            "can_revise": bool(decision == "revision_required" and target and revision_count < max_cycles),
            "revision_count": revision_count,
            "cycles_used": cycles_used,
            "max_revision_cycles": max_cycles,
            "reviewed_at": iso_now(),
            "reasoning_engine": engine,
            "summary": (
                f"Decision: {decision.replace('_', ' ')}"
                + (f" (returning work to {target.replace('_', ' ')})" if target else "")
                + f"; {len(blocking)} blocking issue(s), {len(warnings)} warning(s)."
            ),
        }

        ctx.log(feedback["summary"], agent=self.name, event_type="critic_review",
                level="warning" if decision != "approved" else "info")
        for issue in blocking:
            ctx.log(f"Blocking issue: {issue['issue']}", agent=self.name, event_type="critic_issue", level="warning")

        return AgentResult(
            updates={
                "critic_feedback": feedback,
                "approval_status": approval_status,
                "quality_assessment": state_quality,
                "revision_count": cycles_used,
                "revision_history": revision_history,
                "forced_report": forced_report,
                "engine": ctx.llm.engine_label,
            },
            summary=feedback["summary"],
            tools_used=list(self.tools),
            warnings=warnings[:6],
        )

    @staticmethod
    def _pick_target(blocking: list[dict[str, Any]], state: dict[str, Any]) -> str | None:
        visits = state.get("node_visits") or {}
        candidates = []
        for issue in blocking:
            target = issue.get("target")
            if not target:
                continue
            if target == "data_analysis" and not (state.get("data_analysis_results") or {}).get("datasets"):
                continue
            candidates.append(target)
        if not candidates:
            for target in REVISION_PRIORITY:
                if target in {b.get("target") for b in blocking}:
                    candidates.append(target)
        if not candidates:
            return None
        # Prefer issues that have been revisited least often to avoid a loop.
        candidates.sort(key=lambda target: (visits.get(target, 0), REVISION_PRIORITY.index(target) if target in REVISION_PRIORITY else 99))
        return candidates[0]
