"""Agent 1 - Research Lead: scoping, objectives, methodology and task plan."""
from __future__ import annotations

import re
from typing import Any

from .base import AgentContext, AgentResult, BaseAgent, iso_now
from ..services.literature import keywords

DOMAINS: dict[str, set[str]] = {
    "Biomedical Science": {"gene", "protein", "cell", "disease", "patient", "clinical", "cancer", "drug", "therapy", "biomarker", "immune"},
    "Neuroscience": {"brain", "neural", "cognition", "cognitive", "memory", "sleep", "neuron", "eeg", "fmri"},
    "Psychology": {"behavior", "behaviour", "psychological", "anxiety", "depression", "personality", "motivation", "emotion", "attention"},
    "Epidemiology & Public Health": {"incidence", "prevalence", "mortality", "public health", "vaccine", "outbreak", "population", "risk factor"},
    "Environmental Science": {"climate", "temperature", "emission", "pollution", "ecosystem", "biodiversity", "carbon", "rainfall", "soil"},
    "Economics & Finance": {"market", "price", "inflation", "gdp", "income", "trade", "investment", "revenue", "economic", "wage"},
    "Social Science": {"education", "inequality", "gender", "migration", "policy", "survey", "society", "employment"},
    "Computer Science & AI": {"algorithm", "machine learning", "neural network", "dataset", "model", "software", "llm", "classification", "accuracy"},
    "Physics & Astronomy": {"particle", "quantum", "galaxy", "energy", "relativity", "photon", "spectrum", "astronom"},
    "Chemistry & Materials": {"molecule", "reaction", "catalyst", "compound", "polymer", "synthesis", "material"},
}

OUTCOME_HINTS = ("outcome", "response", "target", "score", "yield", "rate", "survival", "price", "sales", "revenue", "risk", "count", "growth", "efficiency")


def detect_domain(text: str) -> tuple[str, float]:
    tokens = keywords(text)
    lowered = text.lower()
    best, best_score = "General Science", 0
    for domain, vocabulary in DOMAINS.items():
        score = len(tokens & vocabulary) + sum(1 for term in vocabulary if " " in term and term in lowered)
        if score > best_score:
            best, best_score = domain, score
    total = max(len(tokens), 1)
    return best, round(min(best_score / max(total * 0.25, 1), 1.0), 2)


def _title_from_question(question: str) -> str:
    cleaned = re.sub(r"^\s*(what|how|why|does|do|is|are|can|whether)\b", "", question.strip(), flags=re.I).strip(" ?.")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        cleaned = question.strip()
    return (cleaned[0].upper() + cleaned[1:])[:180]


class ResearchLeadAgent(BaseAgent):
    name = "research_lead"
    tools = ["domain classifier", "keyword extraction", "LLM (optional)"]

    def execute(self, state: dict[str, Any], ctx: AgentContext) -> AgentResult:
        ctx.check_cancelled()
        question = state.get("research_question", "")
        dataset_names = [d.get("original_filename") for d in state.get("datasets") or []]
        domain, confidence = detect_domain(f"{question} {state.get('research_domain') or ''}")
        explicit_domain = state.get("research_domain") or None
        terms = sorted(keywords(question))[:12]
        has_data = bool(dataset_names)

        objectives = [
            f"Characterise the current scientific evidence relevant to: {question}",
            "Translate the question into falsifiable hypotheses with explicit null and alternative statements",
            "Quantify the strength of association using assumption-aware statistical methods"
            if has_data
            else "Define the data that would be required to test the question empirically",
            "Report uncertainty, limitations and reproducibility metadata rather than asserting conclusions",
        ]
        research_questions = [
            f"What is already established about {', '.join(terms[:3]) or 'the research topic'} in the indexed literature?",
            f"Is there a measurable association between the candidate predictor(s) and the outcome implied by: {question}",
            "Which confounders, effect modifiers and biases could distort that association?",
        ]
        required_data = (
            [
                "Numeric outcome variable with documented measurement procedure",
                "At least one predictor (numeric or categorical grouping) at the individual record level",
                "Covariates that could confound the predictor-outcome relationship",
                "Provenance and collection time window for the records",
            ]
            if not has_data
            else [
                f"Provided dataset(s): {', '.join(str(n) for n in dataset_names)}",
                "Sample size sufficient for the assumptions of the chosen test (>= 30 records recommended)",
                "Documented units and coding scheme for each variable",
                "Covariates for confounding control where available",
            ]
        )

        plan: dict[str, Any] = {
            "research_title": state.get("research_title") or _title_from_question(question),
            "domain": explicit_domain or domain,
            "domain_confidence": confidence,
            "keywords": terms,
            "objectives": objectives,
            "research_questions": research_questions,
            "scope": {
                "in_scope": [
                    "Retrieval and synthesis of indexed literature",
                    "Descriptive and inferential analysis of the supplied data",
                    "Explicit uncertainty and limitation reporting",
                ],
                "out_of_scope": [
                    "Causal identification without an experimental or quasi-experimental design",
                    "Wet-lab, clinical or field data collection",
                    "Claims generalising beyond the analysed sample",
                ],
            },
            "methodology_proposal": (
                "Sequential multi-agent pipeline: scoping -> live literature retrieval -> dataset profiling -> "
                "hypothesis formalisation -> assumption-aware statistical testing -> independent critic review -> report."
            ),
            "research_methodology": (
                "A quantitative, observational secondary-analysis design. Literature is retrieved from OpenAlex, "
                "Semantic Scholar and Crossref. Variables are profiled with pandas, hypotheses are stated as H0/H1, "
                "and association is estimated with correlation, group-comparison or regression methods selected by "
                "variable type. Assumptions are tested; effect sizes and 95% confidence intervals are reported."
                if has_data
                else "A descriptive literature synthesis design. No dataset was supplied, so the study characterises "
                "the published evidence and states which data would be needed to test the question empirically."
            ),
            "required_data": required_data,
            "task_plan": [
                {"step": 1, "agent": "research_lead", "output": "research plan, objectives and methodology"},
                {"step": 2, "agent": "literature_review", "output": "papers, findings, gaps, conflicts"},
                {"step": 3, "agent": "data_analysis", "output": "dataset profile, quality report, cleaned copy"},
                {"step": 4, "agent": "hypothesis_generation", "output": "H0/H1, variables, suggested test"},
                {"step": 5, "agent": "experiment", "output": "test statistics, effect sizes, charts"},
                {"step": 6, "agent": "evidence_synthesis", "output": "cross-study synthesis, conflicts, gaps, certainty"},
                {"step": 7, "agent": "critic", "output": "independent review and approval decision"},
                {"step": 8, "agent": "report", "output": "Markdown and PDF scientific report"},
            ],
            "expected_deliverables": [
                "Structured literature review with resolvable identifiers",
                "Data quality and descriptive-statistics report",
                "Falsifiable hypothesis with null and alternative statements",
                "Statistical results with effect sizes, confidence intervals and assumptions",
                "Independent critic assessment",
                "PDF and Markdown scientific report",
            ],
            "missing_information": [
                "Measurement protocol and units for uploaded variables"
                if has_data
                else "No raw dataset was supplied; empirical testing is not possible until data is provided",
                "Target population and sampling frame",
                "Whether the question intends association or causation",
            ],
        }

        engine = "deterministic-rules"
        if ctx.llm.available:
            payload, engine = self._narrative(
                ctx,
                system=(
                    "You are a senior research lead. Return STRICT JSON only. Base everything on the user's "
                    "question; never invent facts, datasets or citations."
                ),
                prompt=(
                    f"Research question: {question}\nDomain (detected): {plan['domain']}\n"
                    f"Dataset supplied: {has_data}\n\n"
                    "Refine the plan. Return JSON with keys: research_title (string), objectives (array of 3-5 "
                    "strings), research_questions (array of 2-4 strings), methodology (string), "
                    "scope_in (array), scope_out (array), missing_information (array)."
                ),
                json_mode=True,
            )
            if isinstance(payload, dict):
                if isinstance(payload.get("research_title"), str) and len(payload["research_title"]) > 8:
                    plan["research_title"] = payload["research_title"].strip()[:200]
                for key, field in (("objectives", "objectives"), ("research_questions", "research_questions"),
                                   ("scope_in", None), ("scope_out", None), ("missing_information", "missing_information")):
                    value = payload.get(key)
                    if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
                        if key == "scope_in":
                            plan["scope"]["in_scope"] = value
                        elif key == "scope_out":
                            plan["scope"]["out_of_scope"] = value
                        else:
                            plan[field] = value
                if isinstance(payload.get("methodology"), str) and len(payload["methodology"]) > 20:
                    plan["research_methodology"] = payload["methodology"].strip()

        plan["problem_statement"] = (
            f"The question \u201c{question}\u201d requires evidence that is currently dispersed across the literature"
            + (" and a supplied dataset whose statistical structure has not yet been characterised." if has_data
               else ", and no primary data has been supplied to test it empirically.")
        )
        plan["reasoning_engine"] = engine
        plan["completed_at"] = iso_now()

        if not state.get("research_title"):
            ctx.project.research_title = plan["research_title"]

        summary = (
            f"Scoped the question in {plan['domain']} with {len(plan['objectives'])} objectives, "
            f"{len(plan['task_plan'])} workflow tasks and {'a dataset-backed' if has_data else 'a literature-only'} methodology."
        )
        ctx.log(summary, agent=self.name, event_type="plan_complete")
        return AgentResult(
            updates={"research_plan": plan, "research_title": plan["research_title"], "engine": engine},
            summary=summary,
            tools_used=list(self.tools),
            warnings=[] if ctx.llm.available else ["LLM provider not configured: rule-based planning used."],
        )
