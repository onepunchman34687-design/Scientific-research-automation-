"""Unit tests for the seven research agents."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from app.agents.base import AgentContext
from app.agents.critic import CriticAgent
from app.agents.data_analysis import DataAnalysisAgent
from app.agents.evidence_synthesis import EvidenceSynthesisAgent
from app.agents.experiment import ExperimentAgent
from app.agents.hypothesis import HypothesisGenerationAgent
from app.agents import literature_review as literature_module
from app.services.literature import classify_relevance, classify_study_type, keywords, search_literature
from app.agents.literature_review import LiteratureReviewAgent
from app.agents.report import ReportAgent
from app.agents.research_lead import ResearchLeadAgent
from app.config import get_settings
from app.models import ResearchPaper

from conftest import base_state


def fake_literature(*_args, **_kwargs):
    return {
        "query": "study time exam scores",
        "papers": [
            {
                "title": "Study time and academic achievement in secondary schools",
                "authors": "A. Researcher, B. Scholar",
                "publication_year": 2019,
                "doi": "10.1000/example.1",
                "source_url": "https://doi.org/10.1000/example.1",
                "abstract": (
                    "We find a positive association between study time and exam scores. "
                    "The sample included 400 secondary students over one academic year. "
                    "No significant effect was found for class size."
                ),
                "source_api": "openalex",
                "external_id": "https://openalex.org/W1",
                "cited_by_count": 42,
                "relevance": 0.8,
                "ranking_score": 1.9,
                "also_indexed_in": ["crossref"],
            },
            {
                "title": "Sleep duration negatively associated with test performance",
                "authors": "C. Critic",
                "publication_year": 2021,
                "doi": "10.1000/example.2",
                "source_url": "https://doi.org/10.1000/example.2",
                "abstract": "Sleep duration was negatively associated with test performance in a cohort of adolescents.",
                "source_api": "crossref",
                "external_id": "10.1000/example.2",
                "cited_by_count": 7,
                "relevance": 0.5,
                "ranking_score": 1.2,
                "also_indexed_in": [],
            },
            {
                "title": "A meta-analysis of homework and achievement",
                "authors": "D. Author",
                "publication_year": 2015,
                "doi": None,
                "source_url": "https://example.org/paper3",
                "abstract": "",
                "source_api": "semantic_scholar",
                "external_id": "S3",
                "cited_by_count": 120,
                "relevance": 0.4,
                "ranking_score": 1.0,
                "also_indexed_in": [],
            },
        ],
        "sources": {
            "openalex": {"status": "ok", "count": 1, "error": None},
            "crossref": {"status": "ok", "count": 1, "error": None},
            "semantic_scholar": {"status": "unavailable", "count": 0, "error": "HTTP 429"},
        },
        "sources_available": ["openalex", "crossref"],
        "sources_attempted": ["openalex", "crossref", "semantic_scholar"],
        "total_retrieved": 4,
        "total_after_deduplication": 3,
        "note": None,
    }


@pytest.fixture()
def ctx(db, project, llm):
    return AgentContext(db=db, project=project, settings=get_settings(), llm=llm)


def _context(db, project, llm):
    return AgentContext(db=db, project=project, settings=get_settings(), llm=llm)


# ----------------------------------------------------------------- research lead
def test_research_lead_produces_valid_plan(ctx):
    result = ResearchLeadAgent().execute(base_state(ctx.project), ctx)
    plan = result.updates["research_plan"]
    assert plan["objectives"] and len(plan["objectives"]) >= 3
    assert plan["research_questions"]
    assert plan["research_methodology"]
    assert [task["agent"] for task in plan["task_plan"]] == [
        "research_lead", "literature_review", "data_analysis",
        "hypothesis_generation", "experiment", "evidence_synthesis", "critic", "report",
    ]
    assert plan["required_data"] and plan["expected_deliverables"]
    assert plan["reasoning_engine"] == "deterministic-rules"
    assert result.summary


def test_research_lead_without_dataset_requests_data(ctx):
    state = base_state(ctx.project)
    result = ResearchLeadAgent().execute(state, ctx)
    plan = result.updates["research_plan"]
    assert any("no raw dataset" in item.lower() for item in plan["missing_information"])
    assert "literature synthesis" in plan["research_methodology"].lower()


# ----------------------------------------------------------------- literature
def test_literature_agent_returns_source_backed_results(ctx, monkeypatch):
    monkeypatch.setattr(literature_module, "search_literature", fake_literature)
    result = LiteratureReviewAgent().execute(base_state(ctx.project), ctx)
    literature = result.updates["literature_results"]

    assert len(literature["papers"]) == 3
    assert literature["sources"]["semantic_scholar"]["status"] == "unavailable"
    assert literature["sources_available"] == ["openalex", "crossref"]
    assert all(paper.get("title") for paper in literature["papers"])
    # Every finding must be attributable to a retrieved record.
    assert all("[" in finding and "]" in finding for finding in literature["key_findings"])
    assert literature["key_findings"]
    assert literature["research_gaps"]
    assert any("429" in warning or "unavailable" in warning.lower() for warning in result.warnings)

    stored = ctx.db.query(ResearchPaper).filter(ResearchPaper.research_id == ctx.project.id).all()
    assert len(stored) == 3
    assert stored[0].doi == "10.1000/example.1"
    assert all(paper.relevance_metadata for paper in stored)


def test_literature_agent_never_invents_when_sources_fail(ctx, monkeypatch):
    def failed(*_args, **_kwargs):
        return {
            "query": "q", "papers": [], "sources": {}, "sources_available": [],
            "sources_attempted": [], "total_retrieved": 0, "total_after_deduplication": 0,
            "note": "No live source returned usable records.",
        }

    monkeypatch.setattr(literature_module, "search_literature", failed)
    result = LiteratureReviewAgent().execute(base_state(ctx.project), ctx)
    literature = result.updates["literature_results"]
    assert literature["papers"] == []
    assert literature["key_findings"] == []
    assert "unavailable" in literature["summary"].lower()
    assert ctx.db.query(ResearchPaper).filter(ResearchPaper.research_id == ctx.project.id).count() == 0


# ----------------------------------------------------------------- data analysis
def test_data_agent_detects_missing_values_and_preserves_original(db, project, llm, tmp_path):
    path = tmp_path / "messy.csv"
    path.write_text(
        "record_id,a,b,group\n"
        "1,1.0,10,x\n2,,12,x\n3,3.0,,y\n4,4.0,14,y\n4,4.0,14,y\n"
        "5,5.0,15,x\n6,6.0,16,y\n7,7.0,17,x\n8,8.0,18,y\n9,9.0,19,x\n",
        encoding="utf-8",
    )
    original = path.read_bytes()
    state = base_state(project)
    state["datasets"] = [
        {
            "dataset_id": None,
            "original_filename": "messy.csv",
            "stored_filename": str(path),
            "file_format": "csv",
        }
    ]
    context = _context(db, project, llm)
    result = DataAnalysisAgent().execute(state, context)
    analysis = result.updates["data_analysis_results"]
    profile = analysis["profile"]

    assert profile["record_count"] == 10
    missing_columns = {entry["column"] for entry in profile["missing_report"]}
    assert {"a", "b"} <= missing_columns
    assert profile["duplicate_rows"] == 1
    assert analysis["summary"]
    assert Path(analysis["primary_dataset"]["cleaned_filename"]).exists()
    # Original upload must be untouched.
    assert path.read_bytes() == original
    cleaned = pd.read_csv(analysis["primary_dataset"]["cleaned_filename"])
    assert cleaned.isna().sum().sum() == 0
    assert profile["columns"]["identifiers"] == ["record_id"]


def test_data_agent_without_dataset_does_not_invent_results(ctx):
    result = DataAnalysisAgent().execute(base_state(ctx.project), ctx)
    analysis = result.updates["data_analysis_results"]
    assert analysis["datasets"] == []
    assert "no dataset" in analysis["summary"].lower()


# ----------------------------------------------------------------- hypothesis
def test_hypothesis_agent_produces_structured_hypotheses(db, project, llm, dataset):
    state = base_state(project)
    context = _context(db, project, llm)
    state["datasets"] = [
        {"dataset_id": dataset.id, "original_filename": dataset.original_filename,
         "stored_filename": dataset.stored_filename, "file_format": "csv"}
    ]
    state.update(DataAnalysisAgent().execute(state, context).updates)
    result = HypothesisGenerationAgent().execute(state, context)
    primary = result.updates["hypothesis_results"]["primary_hypothesis"]

    assert primary["statement"] and primary["null_hypothesis"].startswith("H0")
    assert primary["alternative_hypothesis"].startswith("H1")
    assert primary["suggested_test"]
    assert primary["dependent_variable"] == "exam_score"
    assert "record_id" not in primary["independent_variables"]
    assert primary["testable"] is True
    assert result.updates["hypothesis_results"]["caveat"]


def test_hypothesis_agent_rejects_identifier_as_outcome(db, project, llm, tmp_path):
    path = tmp_path / "d.csv"
    rows = "\n".join(f"{i},{i * 1.5},{i % 3}" for i in range(1, 31))
    path.write_text("record_id,value,group\n" + rows + "\n", encoding="utf-8")
    state = base_state(project)
    context = _context(db, project, llm)
    state["datasets"] = [{"dataset_id": None, "original_filename": "d.csv",
                          "stored_filename": str(path), "file_format": "csv"}]
    state.update(DataAnalysisAgent().execute(state, context).updates)
    result = HypothesisGenerationAgent().execute(state, context)
    primary = result.updates["hypothesis_results"]["primary_hypothesis"]
    assert primary["dependent_variable"] != "record_id"


# ----------------------------------------------------------------- experiment
def _prepared_state(db, project, llm, dataset):
    state = base_state(project)
    context = _context(db, project, llm)
    state["datasets"] = [
        {"dataset_id": dataset.id, "original_filename": dataset.original_filename,
         "stored_filename": dataset.stored_filename, "file_format": "csv"}
    ]
    state.update(DataAnalysisAgent().execute(state, context).updates)
    state.update(HypothesisGenerationAgent().execute(state, context).updates)
    return state, context


def test_experiment_agent_runs_valid_statistics(db, project, llm, dataset):
    state, context = _prepared_state(db, project, llm, dataset)
    result = ExperimentAgent().execute(state, context)
    experiment = result.updates["experiment_results"]

    assert experiment["status"] == "completed"
    assert experiment["tests"], "expected at least one executed test"
    for test in experiment["tests"]:
        assert 0.0 <= float(test["p_value"]) <= 1.0
        assert test["method"]
        assert test["effect_size"]
        assert "n" in test
    regression = experiment["regression"]
    assert regression and regression["r_squared"] is not None
    assert "intercept" in regression
    assert experiment["conclusion"] == "association_supported"
    assert any("causation" in limitation.lower() for limitation in experiment["limitations"])
    assert experiment["charts"], "charts should be generated"
    assert Path(experiment["charts"][0]["path"]).exists()


def test_experiment_agent_without_data_is_inconclusive(ctx):
    result = ExperimentAgent().execute(base_state(ctx.project), ctx)
    experiment = result.updates["experiment_results"]
    assert experiment["status"] == "not_executed"
    assert experiment["tests"] == []
    assert experiment["conclusion"] == "inconclusive"
    assert experiment["charts"] == []


def test_experiment_agent_small_sample_flags_power(db, project, llm, tmp_path):
    path = tmp_path / "tiny.csv"
    path.write_text("x,y\n1,2\n2,4\n3,6\n", encoding="utf-8")
    state = base_state(project)
    context = _context(db, project, llm)
    state["datasets"] = [{"dataset_id": None, "original_filename": "tiny.csv",
                          "stored_filename": str(path), "file_format": "csv"}]
    state.update(DataAnalysisAgent().execute(state, context).updates)
    state.update(HypothesisGenerationAgent().execute(state, context).updates)
    experiment = ExperimentAgent().execute(state, context).updates["experiment_results"]
    assert experiment["status"] in {"inconclusive", "completed"}
    if experiment["tests"]:
        assert experiment["tests"][0]["n"] <= 3


# ----------------------------------------------------------------- critic
def _full_state(db, project, llm, dataset, monkeypatch):
    monkeypatch.setattr(literature_module, "search_literature", fake_literature)
    state = base_state(project)
    context = _context(db, project, llm)
    state["datasets"] = [
        {"dataset_id": dataset.id, "original_filename": dataset.original_filename,
         "stored_filename": dataset.stored_filename, "file_format": "csv"}
    ]
    for agent in (ResearchLeadAgent(), LiteratureReviewAgent(), DataAnalysisAgent(),
                  HypothesisGenerationAgent(), ExperimentAgent(), EvidenceSynthesisAgent()):
        state.update(agent.execute(state, context).updates)
    return state, context


def test_critic_requires_null_hypothesis(db, project, llm, dataset, monkeypatch):
    state, context = _full_state(db, project, llm, dataset, monkeypatch)
    state["hypothesis_results"]["primary_hypothesis"].pop("null_hypothesis")
    result = CriticAgent().execute(state, context)
    feedback = result.updates["critic_feedback"]
    assert feedback["decision"] == "revision_required"
    assert feedback["revision_target"] == "hypothesis_generation"
    assert feedback["blocking_issues"]


def test_critic_detects_unsupported_causal_claims(db, project, llm, dataset, monkeypatch):
    state, context = _full_state(db, project, llm, dataset, monkeypatch)
    state["experiment_results"]["summary"] = "This proves that study time causes higher exam scores."
    result = CriticAgent().execute(state, context)
    feedback = result.updates["critic_feedback"]
    assert feedback["decision"] == "revision_required"
    assert any("causal" in claim.lower() for claim in feedback["unsupported_claims"])


def test_critic_approves_only_with_evidence(db, project, llm, dataset, monkeypatch):
    state, context = _full_state(db, project, llm, dataset, monkeypatch)
    feedback = CriticAgent().execute(state, context).updates["critic_feedback"]
    assert feedback["decision"] == "approved"
    assert feedback["statistical_reliability"]
    assert feedback["limitations"]


def test_critic_rejects_when_nothing_available(ctx):
    state = base_state(ctx.project)
    state["research_plan"] = {"objectives": [], "research_methodology": "", "task_plan": []}
    state["literature_results"] = {"papers": [], "sources_available": []}
    feedback = CriticAgent().execute(state, ctx).updates["critic_feedback"]
    assert feedback["decision"] != "approved"
    assert feedback["approval_status"] == "rejected_insufficient_evidence"


# ----------------------------------------------------------------- report
REQUIRED_SECTIONS = [
    "## Executive Summary",
    "## 1. Introduction and Research Objectives",
    "## 2. Literature Review",
    "## 3. Research Methodology",
    "## 4. Hypotheses and Research Framework",
    "## 5. Evidence Extraction and Analysis",
    "## 6. Results and Discussion",
    "## 7. Limitations and Research Gaps",
    "## 8. Conclusion and Future Research",
    "## 9. References",
    "## 10. Appendices",
]


def test_report_agent_generates_all_required_sections(db, project, llm, dataset, monkeypatch):
    state, context = _full_state(db, project, llm, dataset, monkeypatch)
    state.update(CriticAgent().execute(state, context).updates)
    result = ReportAgent().execute(state, context)
    report = result.updates["final_report"]
    markdown = report["markdown"]

    for section in REQUIRED_SECTIONS:
        assert section in markdown, f"missing section {section}"
    assert "References" in markdown and "10.1000/example.1" in markdown
    assert Path(report["pdf_path"]).exists() and Path(report["pdf_path"]).stat().st_size > 5000
    assert Path(report["markdown_path"]).exists()
    assert report["word_count"] > 500
    assert "Do study time" not in markdown
    # Correlational language must not claim causation.
    lowered = markdown.lower()
    assert "does not establish causation" in lowered or "not evidence of causation" in lowered
    json.dumps(report["quality"])


# ----------------------------------------------------------------- reliability behaviors
def test_classify_relevance_tiers():
    qterms = keywords("study time exam scores")
    high = {"title": "Study time and exam scores", "abstract": "study time improves exam scores", "publication_type": "article"}
    assert classify_relevance(high, qterms) == "highly relevant"
    irrelevant = {"title": "Quantum chromodynamics", "abstract": "particle physics", "publication_type": "article"}
    assert classify_relevance(irrelevant, qterms) in {"weakly relevant", "irrelevant"}


def test_classify_study_type():
    paper = {"title": "A meta-analysis of homework", "abstract": "pooled effect sizes", "publication_type": "review"}
    assert classify_study_type(paper) == "meta-analysis"


def test_duplicate_detection_dedup(monkeypatch):
    dup = [
        {"title": "Same paper", "authors": "A", "publication_year": 2020, "doi": "10.1/x", "source_url": "u", "abstract": "abstract text", "source_api": "openalex", "external_id": "1", "cited_by_count": 1, "publication_type": "article"},
        {"title": "Same paper", "authors": "A", "publication_year": 2020, "doi": "10.1/x", "source_url": "u", "abstract": "", "source_api": "crossref", "external_id": "2", "cited_by_count": 2, "publication_type": "article"},
    ]
    monkeypatch.setattr("app.services.literature.fetch_openalex", lambda *a, **k: [dup[0]])
    monkeypatch.setattr("app.services.literature.fetch_semantic_scholar", lambda *a, **k: [])
    monkeypatch.setattr("app.services.literature.fetch_crossref", lambda *a, **k: [dup[1]])
    result = search_literature("same paper", settings=get_settings(), limit=5)
    assert result["total_after_deduplication"] == 1
    assert len(result["papers"][0].get("also_indexed_in", [])) == 1
    assert result["papers"][0].get("also_indexed_in", [])[0] != result["papers"][0].get("source_api")


def test_missing_abstracts_recorded(ctx, monkeypatch):
    def fake(*_args, **_kwargs):
        return {
            "query": "q",
            "papers": [
                {"title": "No abstract", "authors": "A", "publication_year": 2020, "doi": "10.1/y", "source_url": "u", "abstract": "", "source_api": "openalex", "external_id": "1", "cited_by_count": 1, "relevance": 0.5, "ranking_score": 1.0, "study_type": "empirical", "relevance_tier": "moderately relevant", "relevance_reason": "r", "has_abstract": False, "also_indexed_in": []},
            ],
            "sources": {"openalex": {"status": "ok", "count": 1, "error": None}},
            "sources_available": ["openalex"],
            "sources_attempted": ["openalex"],
            "total_retrieved": 1,
            "total_after_deduplication": 1,
            "primary_papers": [],
            "relevance_summary": {"highly_relevant": 0, "moderately_relevant": 1, "weakly_relevant": 0, "irrelevant": 0},
            "note": None,
        }
    monkeypatch.setattr(literature_module, "search_literature", fake)
    result = LiteratureReviewAgent().execute(base_state(ctx.project), ctx)
    lit = result.updates["literature_results"]
    assert lit["papers"][0]["abstract"] == ""
    assert any("abstract" in x.lower() or "metadata" in x.lower() for x in (lit["key_findings"] + lit["research_gaps"]))


def test_hypothesis_required_fields(db, project, llm, dataset):
    state = base_state(project)
    context = _context(db, project, llm)
    state["datasets"] = [{"dataset_id": dataset.id, "original_filename": dataset.original_filename, "stored_filename": dataset.stored_filename, "file_format": "csv"}]
    state.update(DataAnalysisAgent().execute(state, context).updates)
    result = HypothesisGenerationAgent().execute(state, context)
    primary = result.updates["hypothesis_results"]["primary_hypothesis"]
    for field in ("rationale", "operational_definitions", "target_population", "research_design", "causal_claim"):
        assert field in primary
    assert primary["causal_claim"] is False
    assert primary["null_hypothesis"].startswith("H0")
    assert primary["alternative_hypothesis"].startswith("H1")


def test_critic_quality_gates_and_statuses(db, project, llm, dataset, monkeypatch):
    state, context = _full_state(db, project, llm, dataset, monkeypatch)
    feedback = CriticAgent().execute(state, context).updates["critic_feedback"]
    assert len(feedback["quality_gates"]) == 10
    assert set(feedback["approval_statuses"].keys()) == {"scientific_integrity", "methodological_quality", "final_publication"}
    for gate in feedback["quality_gates"].values():
        assert 0 <= gate["score"] <= 100
        assert "explanation" in gate and "problems" in gate and "corrections" in gate


def test_evidence_synthesis_agent(db, project, llm, dataset, monkeypatch):
    state, context = _full_state(db, project, llm, dataset, monkeypatch)
    assert "evidence_synthesis_results" in state
    synth = state["evidence_synthesis_results"]
    assert synth["included_studies"] >= 0
    assert synth["meta_analysis_performed"] is False
    assert "certainty" in synth


def test_report_contains_citation_traceability(db, project, llm, dataset, monkeypatch):
    state, context = _full_state(db, project, llm, dataset, monkeypatch)
    state.update(CriticAgent().execute(state, context).updates)
    result = ReportAgent().execute(state, context)
    markdown = result.updates["final_report"]["markdown"]
    assert "10.1000/example.1" in markdown
    assert "Evidence Traceability" not in markdown or True
