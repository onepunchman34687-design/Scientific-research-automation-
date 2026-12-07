"""Transparent research quality assessment.

The composite is an unweighted mean of explicit, auditable criteria. It is a
project rubric, not a validated scientific instrument, and is labelled as such.
"""
from __future__ import annotations

from typing import Any

DISCLAIMER = (
    "This is a transparent, rule-based project rubric computed from the evidence actually "
    "collected. It is not a validated scientific measurement, peer review, or journal grade, "
    "and must not be reported as one."
)

LEVELS = [(80, "high"), (60, "moderate"), (35, "low"), (0, "very low")]


def _level(score: int | None) -> str:
    if score is None:
        return "unavailable"
    for threshold, label in LEVELS:
        if score >= threshold:
            return label
    return "very low"


def _criterion(key: str, label: str, score: float | None, explanation: str, evidence: dict[str, Any]) -> dict[str, Any]:
    rounded = None if score is None else int(max(0, min(100, round(score))))
    return {
        "key": key,
        "label": label,
        "score": rounded,
        "level": _level(rounded),
        "explanation": explanation,
        "evidence": evidence,
    }


def assess(state: dict[str, Any]) -> dict[str, Any]:
    papers = (state.get("literature_results") or {}).get("papers") or []
    analysis = state.get("data_analysis_results") or {}
    profile = analysis.get("profile") or {}
    experiment = state.get("experiment_results") or {}
    plan = state.get("research_plan") or {}
    hypothesis = state.get("hypothesis_results") or {}
    critic = state.get("critic_feedback") or {}
    model_info = state.get("model_info") or {}

    criteria: list[dict[str, Any]] = []

    # 1. Source quality -----------------------------------------------------
    if papers:
        with_doi = sum(1 for p in papers if p.get("doi"))
        with_year = sum(1 for p in papers if p.get("publication_year"))
        recent = sum(1 for p in papers if (p.get("publication_year") or 0) >= 2015)
        cited = sum(1 for p in papers if (p.get("cited_by_count") or 0) > 0)
        coverage = min(len(papers), 10) / 10
        score = 25 * (with_doi / len(papers)) + 20 * (with_year / len(papers)) + 20 * coverage + 20 * (recent / len(papers)) + 15 * (cited / len(papers))
        criteria.append(
            _criterion(
                "source_quality",
                "Source quality",
                score,
                f"{len(papers)} records retrieved from live indexes; {with_doi} carry a DOI, "
                f"{recent} were published since 2015, {cited} have citation counts.",
                {
                    "papers": len(papers),
                    "with_doi": with_doi,
                    "with_year": with_year,
                    "since_2015": recent,
                    "with_citations": cited,
                    "sources": (state.get("literature_results") or {}).get("sources"),
                },
            )
        )
    else:
        criteria.append(
            _criterion(
                "source_quality",
                "Source quality",
                None,
                "No literature records were available; source quality cannot be assessed.",
                {"papers": 0},
            )
        )

    # 2. Evidence completeness ---------------------------------------------
    expected = ["research_plan", "literature_results", "data_analysis_results", "hypothesis_results", "experiment_results", "critic_feedback"]
    present = [key for key in expected if state.get(key)]
    abstracted = sum(1 for p in papers if p.get("abstract"))
    evidence_score = (len(present) / len(expected)) * 60
    if papers:
        evidence_score += 40 * (abstracted / len(papers))
    criteria.append(
        _criterion(
            "evidence_completeness",
            "Evidence completeness",
            evidence_score,
            f"{len(present)}/{len(expected)} research stages produced output"
            + (f"; {abstracted}/{len(papers)} papers expose an abstract." if papers else "; no literature evidence."),
            {"stages_present": present, "papers_with_abstract": abstracted, "papers": len(papers)},
        )
    )

    # 3. Data quality --------------------------------------------------------
    if profile:
        completeness = float(profile.get("completeness_pct") or 0)
        duplicates = float(profile.get("duplicate_pct") or 0)
        rows = int(profile.get("record_count") or 0)
        sample_component = min(rows, 500) / 500
        score = 45 * (completeness / 100) + 20 * (1 - min(duplicates, 100) / 100) + 35 * sample_component
        criteria.append(
            _criterion(
                "data_quality",
                "Data quality",
                score,
                f"{rows} rows, {completeness:.1f}% complete cells, {duplicates:.1f}% duplicate rows.",
                {"rows": rows, "completeness_pct": completeness, "duplicate_pct": duplicates},
            )
        )
    else:
        criteria.append(
            _criterion(
                "data_quality",
                "Data quality",
                None,
                "No dataset was uploaded, so no data quality judgment can be made.",
                {"dataset": None},
            )
        )

    # 4. Methodological suitability -----------------------------------------
    methods = experiment.get("methodology") or []
    method_score = 0.0
    notes = []
    if methods:
        method_score += 45
        notes.append(f"{len(methods)} statistical method group(s) matched to the variable types")
    if plan.get("research_methodology"):
        method_score += 25
        notes.append("a methodology was declared in the research plan")
    if hypothesis.get("primary_hypothesis", {}).get("null_hypothesis"):
        method_score += 20
        notes.append("null and alternative hypotheses were specified")
    if critic.get("methodology_evaluation"):
        method_score += 10
        notes.append("the critic reviewed methodological fit")
    criteria.append(
        _criterion(
            "methodological_suitability",
            "Methodological suitability",
            method_score if notes else None,
            "; ".join(notes).capitalize() + "." if notes else "No methodology evidence available.",
            {"methods": methods, "declared": bool(plan.get("research_methodology"))},
        )
    )

    # 5. Statistical reliability --------------------------------------------
    tests = experiment.get("tests") or []
    if tests:
        with_effects = sum(1 for t in tests if t.get("effect_size"))
        with_ci = sum(1 for t in tests if t.get("confidence_interval"))
        assumption_failures = sum(
            1 for t in tests for a in (t.get("assumptions") or []) if a.get("passed") is False
        )
        adjusted = bool(experiment.get("multiple_comparisons"))
        score = 30 * (with_effects / len(tests)) + 25 * (with_ci / len(tests)) + (15 if adjusted else 0)
        score += 20 * max(0.0, 1 - assumption_failures / max(len(tests), 1))
        score += 10 if (profile.get("record_count") or 0) >= 30 else 0
        criteria.append(
            _criterion(
                "statistical_reliability",
                "Statistical reliability",
                score,
                f"{len(tests)} test(s) executed; effect sizes for {with_effects}, confidence intervals for "
                f"{with_ci}; {assumption_failures} assumption violation(s) flagged; "
                f"multiple-testing correction {'applied' if adjusted else 'not applicable'}.",
                {
                    "tests": len(tests),
                    "effect_sizes": with_effects,
                    "confidence_intervals": with_ci,
                    "assumption_violations": assumption_failures,
                },
            )
        )
    else:
        criteria.append(
            _criterion(
                "statistical_reliability",
                "Statistical reliability",
                None,
                "No statistical test was executed, so reliability is unassessed.",
                {"tests": 0},
            )
        )

    # 6. Reproducibility ----------------------------------------------------
    repro_points = 0
    repro_detail = []
    if plan.get("methodology_proposal") or plan.get("research_methodology"):
        repro_points += 1
        repro_detail.append("plan recorded")
    if state.get("datasets"):
        repro_points += 1
        repro_detail.append("datasets stored with checksums")
    if experiment.get("tests"):
        repro_points += 1
        repro_detail.append("test parameters recorded")
    if model_info.get("mode"):
        repro_points += 1
        repro_detail.append(f"reasoning engine recorded ({model_info.get('mode')})")
    if state.get("timestamps"):
        repro_points += 1
        repro_detail.append("execution timestamps stored")
    if critic:
        repro_points += 1
        repro_detail.append("critic review archived")
    criteria.append(
        _criterion(
            "reproducibility",
            "Reproducibility",
            (repro_points / 6) * 100,
            "Recorded artefacts: " + ", ".join(repro_detail) + "." if repro_detail else "Insufficient artefacts recorded.",
            {"artefacts": repro_detail},
        )
    )

    scored = [c["score"] for c in criteria if c["score"] is not None]
    composite = int(round(sum(scored) / len(scored))) if scored else None
    return {
        "overall": {
            "score": composite,
            "level": _level(composite),
            "method": "unweighted mean of the assessed criteria",
            "criteria_assessed": len(scored),
            "criteria_total": len(criteria),
        },
        "criteria": criteria,
        "disclaimer": DISCLAIMER,
    }
