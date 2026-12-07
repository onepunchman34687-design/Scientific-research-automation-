"""Agent 4 - Hypothesis Generation: testable H0/H1 with explicit variable roles."""
from __future__ import annotations

from typing import Any

from .base import AgentContext, AgentResult, BaseAgent, iso_now
from .research_lead import OUTCOME_HINTS


class HypothesisGenerationAgent(BaseAgent):
    name = "hypothesis_generation"
    tools = ["correlation analysis", "variable-role inference", "LLM (optional)"]

    def execute(self, state: dict[str, Any], ctx: AgentContext) -> AgentResult:
        ctx.check_cancelled()
        analysis = state.get("data_analysis_results") or {}
        profile = analysis.get("profile") or {}
        literature = state.get("literature_results") or {}
        plan = state.get("research_plan") or {}
        papers = literature.get("papers") or []

        hypotheses: list[dict[str, Any]] = []
        primary: dict[str, Any] = {}
        variables = self._select_variables(profile)

        if variables.get("dependent"):
            primary = self._from_dataset(variables, profile, len(papers))
            hypotheses.append(primary)
            hypotheses.extend(self._secondary(variables, profile))
        elif papers:
            primary = self._from_literature(state.get("research_question", ""), papers, plan)
            hypotheses.append(primary)
            for index, paper in enumerate(papers[1:3], start=2):
                hypotheses.append(self._literature_hypothesis(index, paper))
        else:
            primary = {
                "id": "H0",
                "statement": "No testable hypothesis could be derived: neither a dataset nor literature records were available.",
                "null_hypothesis": "Not applicable.",
                "alternative_hypothesis": "Not applicable.",
                "independent_variables": [],
                "dependent_variable": None,
                "confounding_variables": [],
                "expected_relationship": "unspecified",
                "suggested_test": "none",
                "testable": False,
                "justification": "Without data or literature there is no evidence base to formalise a hypothesis.",
            }
            hypotheses.append(primary)

        # Enrich hypotheses with the required scientific fields.
        for h in hypotheses:
            self._enrich(h, variables, profile, papers, state.get("research_question", ""))

        engine = "deterministic-rules"
        reasoning = (
            "Variables were chosen from the empirical structure of the dataset: the outcome is the variable "
            "with the strongest aggregate correlation (or an outcome-suggesting name), predictors are those most "
            "strongly associated with it, and remaining correlated variables are treated as candidate confounders."
            if variables.get("dependent")
            else "No dataset was available, so hypotheses were derived from the retrieved literature and remain untested."
        )
        if ctx.llm.available:
            narrative, engine = self._narrative(
                ctx,
                system=(
                    "You are a scientific hypothesis writer. Do not invent data, effect sizes or citations. "
                    "Return JSON only."
                ),
                prompt=(
                    f"Research question: {state.get('research_question')}\n"
                    f"Dataset profile: {profile.get('record_count')} rows; numeric={profile.get('columns', {}).get('numeric')}; "
                    f"categorical={profile.get('columns', {}).get('categorical')}\n"
                    f"Top correlations: {(profile.get('correlation') or {}).get('top_pairs', [])[:6]}\n"
                    f"Literature titles: {[p.get('title') for p in papers[:6]]}\n\n"
                    "Return JSON: {reasoning: string (<=120 words), confounding: array of variable names to consider "
                    "as confounders that exist in the dataset, caveat: string}. Never state a hypothesis as fact."
                ),
                json_mode=True,
            )
            if isinstance(narrative, dict):
                if isinstance(narrative.get("reasoning"), str) and len(narrative["reasoning"]) > 40:
                    reasoning = narrative["reasoning"].strip()
                confounders = narrative.get("confounding")
                if isinstance(confounders, list) and primary:
                    valid = [
                        str(c) for c in confounders
                        if str(c) in (profile.get("columns", {}).get("numeric") or [])
                        and str(c) != primary.get("dependent_variable")
                        and str(c) not in (primary.get("independent_variables") or [])
                    ]
                    if valid:
                        primary["confounding_variables"] = list(dict.fromkeys(
                            (primary.get("confounding_variables") or []) + valid
                        ))[:4]
                        hypotheses[0] = primary

        results = {
            "primary_hypothesis": primary,
            "hypotheses": hypotheses,
            "variables": variables,
            "reasoning": reasoning,
            "caveat": (
                "Hypotheses are AI-generated, testable proposals derived from retrieved literature and dataset "
                "structure. They are not established scientific findings."
            ),
            "reasoning_engine": engine,
            "completed_at": iso_now(),
        }

        summary = (
            f"Formulated {len(hypotheses)} testable hypothesis/hypotheses"
            + (
                f" around outcome '{primary.get('dependent_variable')}' and predictor(s) "
                f"{', '.join(primary.get('independent_variables') or [])}"
                if primary.get("dependent_variable")
                else " based on the retrieved literature (no dataset available to test them)"
            )
            + "."
        )
        ctx.log(summary, agent=self.name, event_type="hypothesis_complete")
        return AgentResult(
            updates={"hypothesis_results": results, "engine": engine},
            summary=summary,
            tools_used=list(self.tools),
        )

    # ------------------------------------------------------------------ logic
    def _select_variables(self, profile: dict[str, Any]) -> dict[str, Any]:
        columns = profile.get("columns") or {}
        numeric = [c for c in (columns.get("numeric") or []) if c not in (profile.get("constant_columns") or [])]
        categorical = [c for c in (columns.get("categorical") or []) if c not in (profile.get("constant_columns") or [])]
        pairs = profile.get("correlation_top_pairs") or []

        influence: dict[str, float] = {}
        for pair in pairs:
            influence[pair["x"]] = influence.get(pair["x"], 0.0) + abs(pair["pearson_r"])
            influence[pair["y"]] = influence.get(pair["y"], 0.0) + abs(pair["pearson_r"])

        dependent: str | None = None
        if numeric:
            hinted = [c for c in numeric if any(hint in c.lower() for hint in OUTCOME_HINTS)]
            eligible = hinted or numeric
            dependent = max(eligible, key=lambda c: influence.get(c, 0.0))
            if influence.get(dependent, 0.0) == 0 and len(numeric) > 1:
                dependent = max(eligible, key=lambda c: c)
        elif categorical:
            dependent = categorical[0]

        independents: list[str] = []
        if dependent:
            correlated = [
                pair for pair in pairs
                if dependent in (pair["x"], pair["y"])
            ]
            for pair in correlated:
                other = pair["y"] if pair["x"] == dependent else pair["x"]
                if other in numeric and other != dependent and other not in independents:
                    independents.append(other)
                if len(independents) >= 2:
                    break
            for column in numeric:
                if column != dependent and column not in independents:
                    independents.append(column)
                if len(independents) >= 2:
                    break
            for column in categorical:
                if column != dependent and column not in independents:
                    independents.append(column)
                if len(independents) >= 3:
                    break

        confounders: list[str] = []
        if dependent:
            for pair in pairs:
                if dependent in (pair["x"], pair["y"]):
                    continue
                if abs(pair["pearson_r"]) >= 0.3:
                    confounders.extend([pair["x"], pair["y"]])
        confounders = [c for c in dict.fromkeys(confounders) if c != dependent and c not in independents][:4]

        return {
            "dependent": dependent,
            "independents": independents,
            "confounders": confounders,
            "numeric": numeric,
            "categorical": categorical,
            "dependent_type": "numeric" if dependent in numeric else ("categorical" if dependent else None),
        }

    def _from_dataset(self, variables: dict[str, Any], profile: dict[str, Any], paper_count: int) -> dict[str, Any]:
        dependent = variables["dependent"]
        independents = variables["independents"]
        predictor = independents[0] if independents else "the leading predictor"
        predictor_type = "categorical" if predictor in variables["categorical"] else "numeric"

        if variables["dependent_type"] == "numeric" and predictor_type == "numeric":
            suggested = "Pearson correlation with 95% confidence interval; Spearman as a rank-based sensitivity check; OLS regression adjusted for available covariates"
            expected = "A non-zero linear association; direction is reported empirically rather than assumed"
            statement = f"There is a statistically significant linear association between {predictor} and {dependent} in the analysed sample."
        elif variables["dependent_type"] == "numeric":
            suggested = "Welch independent-samples t-test (two groups) or one-way ANOVA (more than two groups), with Levene's test for variance homogeneity"
            expected = f"Group-level differences in mean {dependent} across levels of {predictor}"
            statement = f"Mean {dependent} differs significantly across levels of {predictor} in the analysed sample."
        else:
            suggested = "Chi-square test of independence with Cramer's V effect size"
            expected = "A non-random dependency between the two categorical variables"
            statement = f"An association exists between {predictor} and {dependent} (both categorical)."

        null = f"H0: There is no association between {predictor} and {dependent}; any observed association is attributable to sampling variability."
        alternative = f"H1: There is a non-zero association between {predictor} and {dependent} (alpha = 0.05, two-sided)."

        justification = (
            f"The variable roles follow the dataset structure: '{dependent}' is treated as the outcome because "
            f"it aggregates the strongest pairwise correlations"
            + (f", and '{predictor}' shows r = "
               f"{next((p['pearson_r'] for p in (profile.get('correlation_top_pairs') or []) if {p['x'], p['y']} == {predictor, dependent}), 'n/a')}"
               if any({p['x'], p['y']} == {predictor, dependent} for p in (profile.get('correlation_top_pairs') or []))
               else "")
            + f". {paper_count} literature records were retrieved as context; the hypothesis remains untested until the experiment stage."
        )

        return {
            "id": "H1",
            "statement": statement,
            "null_hypothesis": null,
            "alternative_hypothesis": alternative,
            "independent_variables": independents,
            "dependent_variable": dependent,
            "confounding_variables": variables["confounders"],
            "expected_relationship": expected,
            "suggested_test": suggested,
            "testable": True,
            "justification": justification,
            "evidence_refs": [f"dataset:{profile.get('record_count')} rows"],
        }

    def _secondary(self, variables: dict[str, Any], profile: dict[str, Any]) -> list[dict[str, Any]]:
        dependent = variables["dependent"]
        extras: list[dict[str, Any]] = []
        for index, predictor in enumerate(variables["independents"][1:3], start=2):
            if predictor == dependent:
                continue
            kind = "categorical" if predictor in variables["categorical"] else "numeric"
            statement = (
                f"{predictor} is associated with {dependent} in the analysed sample."
                if kind == "numeric"
                else f"Mean {dependent} differs across levels of {predictor}."
            )
            extras.append(
                {
                    "id": f"H{index}",
                    "statement": statement,
                    "null_hypothesis": f"H0: No association between {predictor} and {dependent}.",
                    "alternative_hypothesis": f"H1: A non-zero association exists between {predictor} and {dependent}.",
                    "independent_variables": [predictor],
                    "dependent_variable": dependent,
                    "confounding_variables": [c for c in variables["confounders"] if c != predictor][:3],
                    "expected_relationship": "Non-zero association or group difference.",
                    "suggested_test": (
                        "Pearson/Spearman correlation with OLS regression"
                        if kind == "numeric"
                        else "Welch t-test or one-way ANOVA"
                    ),
                    "testable": True,
                    "justification": "Secondary predictor retained from the correlation structure of the dataset.",
                    "evidence_refs": [f"dataset:{profile.get('record_count')} rows"],
                }
            )
        return extras

    def _from_literature(self, question: str, papers: list[dict[str, Any]], plan: dict[str, Any]) -> dict[str, Any]:
        keywords = (plan.get("keywords") or [])[:4]
        construct = " and ".join(keywords[:2]) if len(keywords) >= 2 else (keywords[0] if keywords else "the studied construct")
        return {
            "id": "H1",
            "statement": (
                f"The published literature reports a consistent, statistically significant association involving "
                f"{construct} for the question: {question}"
            ),
            "null_hypothesis": f"H0: The retrieved literature does not report a consistent association involving {construct}.",
            "alternative_hypothesis": f"H1: The retrieved literature reports a consistent association involving {construct}.",
            "independent_variables": keywords[:1],
            "dependent_variable": keywords[1] if len(keywords) > 1 else None,
            "confounding_variables": [],
            "expected_relationship": "A consistent reported direction across independent studies.",
            "suggested_test": "Evidence synthesis across retrieved records (no primary data available for statistical testing)",
            "testable": False,
            "justification": (
                f"Derived from {len(papers)} retrieved records. No dataset was supplied, so this hypothesis is a "
                "literature-level proposition and cannot be statistically tested within this run."
            ),
            "evidence_refs": [f"paper:{p.get('id') or i + 1}" for i, p in enumerate(papers[:3])],
        }

    def _literature_hypothesis(self, index: int, paper: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": f"H{index}",
            "statement": (
                f"The finding reported in \"{paper.get('title')}\" ({paper.get('publication_year') or 'n.d.'}) is "
                "reproducible in an independent sample."
            ),
            "null_hypothesis": "H0: The reported finding does not replicate in an independent sample.",
            "alternative_hypothesis": "H1: The reported finding replicates in an independent sample.",
            "independent_variables": [],
            "dependent_variable": None,
            "confounding_variables": [],
            "expected_relationship": "Replication of the published direction and magnitude.",
            "suggested_test": "Independent replication study (requires new data collection)",
            "testable": False,
            "justification": "Candidate replication target drawn directly from a retrieved record; not tested in this run.",
            "evidence_refs": [f"paper:{paper.get('id') or index}"],
        }

    @staticmethod
    def _enrich(h: dict[str, Any], variables: dict[str, Any], profile: dict[str, Any], papers: list[dict[str, Any]], question: str) -> None:
        """Ensure each hypothesis carries all required scientific fields."""
        h.setdefault("rationale", h.get("justification") or "Derived from the available evidence base.")
        h.setdefault("operational_definitions", {
            "independent_variable": "Measured as recorded in the dataset or reported in the literature.",
            "dependent_variable": "Measured as recorded in the dataset or reported in the literature.",
        })
        h.setdefault("target_population", "The population represented by the supplied dataset or the populations of the retrieved studies.")
        h.setdefault("research_design", h.get("suggested_test") or "Observational association study (no experimental manipulation)")
        h.setdefault("causal_claim", False)
        # Ensure null/alternative present.
        if not h.get("null_hypothesis"):
            h["null_hypothesis"] = "H0: No association between the independent and dependent variables."
        if not h.get("alternative_hypothesis"):
            h["alternative_hypothesis"] = "H1: A non-zero association exists between the independent and dependent variables."
        if "expected_relationship" not in h:
            h["expected_relationship"] = "To be determined empirically."
        # Add operational definitions refined from variable names when available.
        iv = h.get("independent_variables") or []
        dv = h.get("dependent_variable")
        if iv or dv:
            h["operational_definitions"] = {
                "independent_variable": f"Operationalised as the variable(s): {', '.join(str(x) for x in iv) or 'n/a'}. Measurement follows the dataset's recorded scale.",
                "dependent_variable": f"Operationalised as: {dv}. Measurement follows the dataset's recorded scale.",
            }
