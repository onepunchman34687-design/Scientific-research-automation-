"""Serialisation helpers shared by the API routers."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import ResearchProject, ResearchReport
from ..schemas import (
    AgentOut,
    ApprovalOut,
    DatasetOut,
    ExperimentOut,
    PaperOut,
    ResearchDetail,
    ResearchSummary,
)
from ..workflow.runner import gate_label


def project_summary(project: ResearchProject) -> ResearchSummary:
    return ResearchSummary.model_validate(project)


def pending_gate(project: ResearchProject) -> str | None:
    for approval in project.approvals:
        if approval.status == "pending":
            return approval.gate
    return None


def project_detail(db: Session, project: ResearchProject) -> ResearchDetail:
    report = (
        db.query(ResearchReport)
        .filter(ResearchReport.research_id == project.id)
        .one_or_none()
    )
    agents = sorted(project.agents, key=lambda a: (a.agent_order, a.id))
    return ResearchDetail(
        **ResearchSummary.model_validate(project).model_dump(),
        instructions=project.instructions,
        auto_approve=project.auto_approve,
        quality_json=project.quality_json,
        model_info=project.model_info,
        agents=[AgentOut.model_validate(agent) for agent in agents],
        datasets=[DatasetOut.model_validate(dataset) for dataset in project.datasets],
        papers=[PaperOut.model_validate(paper) for paper in sorted(project.papers, key=lambda p: p.id)],
        experiments=[
            ExperimentOut.model_validate(experiment)
            for experiment in sorted(project.experiments, key=lambda e: e.id)
        ],
        approvals=[
            ApprovalOut(
                id=approval.id,
                gate=approval.gate,
                label=gate_label(approval.gate),
                status=approval.status,
                note=approval.note,
                created_at=approval.created_at,
                decided_at=approval.decided_at,
            )
            for approval in project.approvals
        ],
        has_report=report is not None,
        pending_gate=pending_gate(project),
    )
