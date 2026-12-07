"""Shared research state passed through the LangGraph workflow."""
from __future__ import annotations

import operator
from datetime import datetime, timezone
from typing import Annotated, Any, TypedDict

AGENT_SEQUENCE = [
    "research_lead",
    "literature_review",
    "data_analysis",
    "hypothesis_generation",
    "experiment",
    "evidence_synthesis",
    "critic",
    "report",
]

AGENT_LABELS = {
    "research_lead": "Research Lead",
    "literature_review": "Literature Review",
    "data_analysis": "Data Analysis",
    "hypothesis_generation": "Hypothesis Generation",
    "experiment": "Experiment",
    "evidence_synthesis": "Evidence Synthesis",
    "critic": "Critic",
    "report": "Report Generation",
}

AGENT_RESPONSIBILITIES = {
    "research_lead": "Scopes the question into objectives, methodology and a task plan.",
    "literature_review": "Retrieves real publications and synthesises findings, gaps and conflicts.",
    "data_analysis": "Validates datasets, profiles quality and prepares cleaned copies.",
    "hypothesis_generation": "Derives testable hypotheses with null/alternative pairs and variable roles.",
    "experiment": "Runs assumption-aware statistical tests and produces scientific charts.",
    "evidence_synthesis": "Compares findings across studies, identifies consistency, conflicts and gaps.",
    "critic": "Independently reviews evidence, statistics and claims; approves or requests revision.",
    "report": "Assembles the traceable scientific report and exports PDF/Markdown.",
}


class ResearchState(TypedDict, total=False):
    research_id: int
    research_title: str
    research_question: str
    research_domain: str | None
    instructions: str | None

    uploaded_files: list[dict[str, Any]]
    datasets: list[dict[str, Any]]

    research_plan: dict[str, Any]
    literature_results: dict[str, Any]
    data_analysis_results: dict[str, Any]
    hypothesis_results: dict[str, Any]
    experiment_results: dict[str, Any]
    critic_feedback: dict[str, Any]
    quality_assessment: dict[str, Any]

    approval_status: str
    revision_count: int
    revision_history: list[dict[str, Any]]
    forced_report: bool

    final_report: dict[str, Any]
    execution_status: str
    current_stage: str
    engine: str
    node_visits: dict[str, int]
    start_node: str | None

    errors: Annotated[list[dict[str, Any]], operator.add]
    timestamps: dict[str, str]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def initial_state(
    *,
    research_id: int,
    research_title: str,
    research_question: str,
    research_domain: str | None,
    instructions: str | None,
    datasets: list[dict[str, Any]] | None = None,
) -> ResearchState:
    return ResearchState(
        research_id=research_id,
        research_title=research_title,
        research_question=research_question,
        research_domain=research_domain,
        instructions=instructions,
        uploaded_files=[],
        datasets=datasets or [],
        research_plan={},
        literature_results={},
        data_analysis_results={},
        hypothesis_results={},
        experiment_results={},
        critic_feedback={},
        quality_assessment={},
        approval_status="pending",
        revision_count=0,
        revision_history=[],
        forced_report=False,
        final_report={},
        execution_status="pending",
        current_stage="queued",
        engine="deterministic-rules",
        node_visits={},
        start_node=None,
        errors=[],
        timestamps={"created_at": now_iso()},
    )
