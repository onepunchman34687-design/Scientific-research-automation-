"""Agent 5 - Experiment: statistical execution, assumption checks and charts."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from .base import AgentContext, AgentResult, BaseAgent, iso_now
from ..models import ResearchExperiment
from ..services.charts import build_charts
from ..services.dataio import DatasetError, coerce_types, load_dataframe
from ..services.statistics import run_experiment


class ExperimentAgent(BaseAgent):
    name = "experiment"
    tools = ["SciPy", "Statsmodels", "pandas", "Matplotlib"]

    def execute(self, state: dict[str, Any], ctx: AgentContext) -> AgentResult:
        ctx.check_cancelled()
        analysis = state.get("data_analysis_results") or {}
        profile = analysis.get("profile") or {}
        hypothesis = state.get("hypothesis_results") or {}
        primary = hypothesis.get("primary_hypothesis") or {}
        literature = state.get("literature_results") or {}
        dataset_ref = analysis.get("primary_dataset") or {}

        dependent = primary.get("dependent_variable")
        independents = primary.get("independent_variables") or []

        if not dataset_ref.get("stored_filename"):
            results = {
                "status": "not_executed",
                "reason": (
                    "No dataset was supplied, so no statistical test could be executed. Reporting an experiment "
                    "without data would require fabricating results, which is prohibited."
                ),
                "methodology": [],
                "tests": [],
                "regression": None,
                "charts": [],
                "conclusion": "inconclusive",
                "limitations": [
                    "Empirical testing was not possible because no dataset was provided.",
                    "All data-dependent statements in this report are therefore unavailable.",
                ],
                "summary": "Experiment stage skipped: no dataset available.",
                "reasoning_engine": "deterministic-rules",
                "completed_at": iso_now(),
            }
            ctx.log(results["reason"], agent=self.name, event_type="experiment_skipped", level="warning")
            return AgentResult(
                updates={"experiment_results": results},
                summary="No dataset available; experiment not executed.",
                tools_used=["pandas"],
                warnings=["Experiment not executed: no dataset."],
            )

        source = dataset_ref.get("cleaned_filename") or dataset_ref.get("stored_filename")
        path = Path(source)
        if not path.exists():
            source = dataset_ref.get("stored_filename")
            path = Path(source or "")
        if not path.exists():
            results = {
                "status": "failed",
                "reason": "The prepared dataset could not be located on disk.",
                "tests": [],
                "regression": None,
                "charts": [],
                "conclusion": "inconclusive",
                "limitations": ["Dataset unavailable at experiment time."],
                "summary": "Experiment failed: dataset missing.",
                "reasoning_engine": "deterministic-rules",
                "completed_at": iso_now(),
            }
            ctx.log(results["reason"], agent=self.name, event_type="experiment_failed", level="error")
            return AgentResult(
                updates={
                    "experiment_results": results,
                    "errors": [
                        {
                            "agent": self.name,
                            "stage": "experiment",
                            "message": results["reason"],
                            "severity": "error",
                        }
                    ],
                },
                summary=results["summary"],
                tools_used=["pandas"],
            )

        try:
            frame = load_dataframe(path, "csv")
            frame, _ = coerce_types(frame)
        except DatasetError as exc:
            raise RuntimeError(f"Prepared dataset could not be reloaded: {exc}") from exc

        experiment = run_experiment(frame, dependent, independents, profile)
        engine = "deterministic-rules"

        charts: list[dict[str, Any]] = []
        if experiment.get("tests") or experiment.get("regression"):
            charts = build_charts(frame, profile, experiment, ctx.project.id)

        summary = self._summary(experiment, dependent, independents)
        discussion = self._discussion(experiment, literature)

        if ctx.llm.available and experiment.get("tests"):
            narrative, engine = self._narrative(
                ctx,
                system=(
                    "You are a biostatistician writing an interpretation. Use ONLY the supplied statistics. "
                    "Never claim causation, never invent numbers, and explicitly flag assumptions that failed."
                ),
                prompt=(
                    f"Research question: {state.get('research_question')}\n"
                    f"Hypothesis: {primary.get('statement')}\n"
                    f"Tests: {[{k: t.get(k) for k in ('method','test_statistic','p_value','effect_size','confidence_interval','significant')} for t in experiment.get('tests', [])]}\n"
                    f"Regression: {experiment.get('regression')}\n"
                    f"Assumption issues: {[a for t in experiment.get('tests', []) for a in t.get('assumptions', []) if a.get('passed') is False]}\n"
                    f"Retrieved literature count: {len(literature.get('papers') or [])}\n\n"
                    "Return STRICT JSON: {summary: string (<=120 words, statistics only), discussion: string "
                    "(<=220 words, contextualising against the retrieved literature without inventing citations)}."
                ),
                json_mode=True,
            )
            if isinstance(narrative, dict):
                if isinstance(narrative.get("summary"), str) and len(narrative["summary"]) > 40:
                    summary = narrative["summary"].strip()
                if isinstance(narrative.get("discussion"), str) and len(narrative["discussion"]) > 60:
                    discussion = narrative["discussion"].strip()

        results = {
            **experiment,
            "charts": charts,
            "summary": summary,
            "discussion": discussion,
            "dataset_used": dataset_ref.get("filename"),
            "reasoning_engine": engine,
            "completed_at": iso_now(),
        }

        ctx.db.add(
            ResearchExperiment(
                research_id=ctx.project.id,
                experiment_name=f"Primary hypothesis test (revision {state.get('revision_count', 0)})",
                methodology="; ".join(experiment.get("methodology") or []) or experiment.get("method_selection"),
                results={
                    "dependency": dependent,
                    "independents": independents,
                    "tests": experiment.get("tests"),
                    "multiple_comparisons": experiment.get("multiple_comparisons"),
                    "conclusion": experiment.get("conclusion"),
                },
                statistical_metrics={
                    "regression": experiment.get("regression"),
                    "sample_size": profile.get("record_count"),
                    "alpha": experiment.get("alpha"),
                },
                charts=[{"title": c["title"], "filename": c["filename"], "url": c["url"]} for c in charts],
            )
        )
        ctx.db.flush()

        ctx.log(summary, agent=self.name, event_type="experiment_complete")
        return AgentResult(
            updates={"experiment_results": results, "engine": ctx.llm.engine_label},
            summary=summary,
            tools_used=list(self.tools),
            warnings=list(experiment.get("limitations") or [])[:3],
        )

    @staticmethod
    def _summary(experiment: dict[str, Any], dependent: str | None, independents: list[str]) -> str:
        if not experiment.get("tests"):
            return experiment.get("reason") or "No test could be executed with the available variables."
        tests = experiment["tests"]
        significant = [t for t in tests if t.get("significant")]
        return (
            f"Executed {len(tests)} test(s) for outcome '{dependent}' against "
            f"{', '.join(independents) or 'no predictor'}. "
            f"{len(significant)} reached alpha = 0.05. Evidence status: {experiment.get('conclusion')}."
        )

    @staticmethod
    def _discussion(experiment: dict[str, Any], literature: dict[str, Any]) -> str:
        if not experiment.get("tests"):
            return "No test was executed, so the empirical discussion is unavailable."
        significant = [t for t in experiment["tests"] if t.get("significant")]
        papers = literature.get("papers") or []
        parts = [
            f"The analysis provides evidence of {len(significant)} statistically significant association(s) "
            f"at alpha = 0.05, with effect sizes and confidence intervals reported for each test."
            if significant
            else "No tested association reached the pre-specified significance threshold; this may reflect a true null "
            "relationship, insufficient power, or measurement limitations."
        ]
        if papers:
            parts.append(
                f"These empirical results sit alongside {len(papers)} retrieved publications; direct quantitative "
                "comparison with those studies is not possible here because effect estimates and model specifications "
                "could not be verified from abstracts alone."
            )
        parts.append(
            "Because the design is observational, the reported associations cannot be interpreted as causal effects."
        )
        return " ".join(parts)
