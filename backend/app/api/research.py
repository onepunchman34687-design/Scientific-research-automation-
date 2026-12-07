"""Research project lifecycle, execution and inspection endpoints."""
from __future__ import annotations

import shutil
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, get_owned_project, pagination, rate_limit
from ..models import (
    ResearchAgent,
    ResearchLog,
    ResearchPaper,
    ResearchProject,
    ResearchReport,
    User,
)
from ..schemas import (
    AgentOut,
    CompareOut,
    DashboardStats,
    LogOut,
    ApprovalRequest,
    ResearchCreate,
    ResearchDetail,
    ResearchSummary,
    ResultsOut,
)
from ..services.quality import assess
from ..workflow import runner
from ..workflow.runner import ensure_agent_rows, is_running, jsonable, request_cancel
from ..services.storage import project_dir
from .utils import project_detail, project_summary

router = APIRouter(prefix="/api/research", tags=["research"])

ACTIVE_STATUSES = {"running", "queued", "awaiting_approval"}
STARTABLE = {"draft", "failed", "cancelled"}


def _get(db: Session, research_id: int, user: User) -> ResearchProject:
    project = db.get(ResearchProject, research_id)
    if project is None or project.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research project not found")
    return project


@router.get("/stats", response_model=DashboardStats)
def dashboard_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> DashboardStats:
    projects = (
        db.query(ResearchProject)
        .filter(ResearchProject.user_id == user.id)
        .order_by(ResearchProject.updated_at.desc())
        .all()
    )
    counter: dict[str, int] = {}
    for project in projects:
        counter[project.status] = counter.get(project.status, 0) + 1

    papers = (
        db.query(ResearchPaper)
        .join(ResearchProject, ResearchProject.id == ResearchPaper.research_id)
        .filter(ResearchProject.user_id == user.id)
        .count()
    )
    reports = (
        db.query(ResearchReport)
        .join(ResearchProject, ResearchProject.id == ResearchReport.research_id)
        .filter(ResearchProject.user_id == user.id)
        .count()
    )
    return DashboardStats(
        total=len(projects),
        completed=counter.get("completed", 0),
        active=counter.get("running", 0) + counter.get("queued", 0),
        awaiting_approval=counter.get("awaiting_approval", 0),
        failed=counter.get("failed", 0),
        draft=counter.get("draft", 0),
        papers_retrieved=papers,
        reports_generated=reports,
        total_revisions=sum(int(p.revision_count or 0) for p in projects),
        recent=[project_summary(p) for p in projects[:8]],
        status_breakdown=[
            {"status": key, "count": value} for key, value in sorted(counter.items(), key=lambda kv: -kv[1])
        ],
    )


@router.get("/compare", response_model=CompareOut)
def compare_research(
    left: int = Query(...),
    right: int = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompareOut:
    first = _get(db, left, user)
    second = _get(db, right, user)
    if first.id == second.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose two different research projects")

    def agent_map(project: ResearchProject) -> list[AgentOut]:
        return [AgentOut.model_validate(a) for a in sorted(project.agents, key=lambda a: (a.agent_order, a.id))]

    def state(project: ResearchProject) -> dict[str, Any]:
        return project.state_json or {}

    def highlight(project: ResearchProject) -> dict[str, Any]:
        data = state(project)
        return {
            "hypothesis": (data.get("hypothesis_results") or {}).get("primary_hypothesis", {}).get("statement"),
            "conclusion": (data.get("experiment_results") or {}).get("conclusion"),
            "papers": len((data.get("literature_results") or {}).get("papers") or []),
            "tests": len((data.get("experiment_results") or {}).get("tests") or []),
            "quality": (project.quality_json or {}).get("overall", {}),
            "literature_summary": (data.get("literature_results") or {}).get("summary"),
            "critic_decision": (data.get("critic_feedback") or {}).get("decision"),
        }

    return CompareOut(
        left=project_summary(first),
        right=project_summary(second),
        agents={"left": agent_map(first), "right": agent_map(second)},
        highlight={"left": highlight(first), "right": highlight(second)},
    )


@router.get("", response_model=list[ResearchSummary])
def list_research(
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=200),
    pagination_pair: tuple[int, int] = Depends(pagination),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ResearchSummary]:
    limit, offset = pagination_pair
    query = db.query(ResearchProject).filter(ResearchProject.user_id == user.id)
    if status_filter:
        query = query.filter(ResearchProject.status == status_filter)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(ResearchProject.research_title.ilike(pattern), ResearchProject.research_question.ilike(pattern))
        )
    projects = query.order_by(ResearchProject.created_at.desc()).offset(offset).limit(limit).all()
    return [project_summary(project) for project in projects]


@router.post("", response_model=ResearchDetail, status_code=status.HTTP_201_CREATED)
def create_research(
    payload: ResearchCreate,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResearchDetail:
    rate_limit(f"create:{user.id}", limit=40)
    title = (payload.research_title or "").strip()
    if not title:
        compact = " ".join(payload.research_question.split())
        title = (compact[:177] + "...") if len(compact) > 180 else compact
    project = ResearchProject(
        user_id=user.id,
        research_title=title,
        research_question=payload.research_question,
        research_domain=payload.research_domain,
        instructions=payload.instructions,
        auto_approve=payload.auto_approve,
        status="draft",
        approval_status="pending",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    ensure_agent_rows(db, project)
    db.refresh(project)
    db.add(ResearchLog(research_id=project.id, event_type="created", message="Research project created.", level="info"))
    db.commit()
    db.refresh(project)
    return project_detail(db, project)


@router.get("/{research_id}", response_model=ResearchDetail)
def get_research(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> ResearchDetail:
    return project_detail(db, project)


@router.delete("/{research_id}", status_code=status.HTTP_200_OK)
def delete_research(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> dict[str, Any]:
    if is_running(project.id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cancel the running workflow before deleting")
    identifier = project.id
    directory = project_dir(identifier)
    db.delete(project)
    db.commit()
    try:
        if directory.exists() and directory.is_dir():
            shutil.rmtree(directory)
    except OSError:
        pass
    return {"deleted": True, "research_id": identifier}


@router.post("/{research_id}/start", response_model=ResearchDetail)
def start_research(
    project: ResearchProject = Depends(get_owned_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResearchDetail:
    rate_limit(f"start:{user.id}", limit=20)
    if project.status == "awaiting_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This research is waiting for human approval. Approve the pending gate first.",
        )
    if project.status not in STARTABLE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Research cannot start from status '{project.status}'",
        )
    ensure_agent_rows(db, project)
    project.cancel_requested = False
    project.status = "running"
    project.error_message = None
    db.commit()
    if not runner.start_workflow(project.id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Workflow is already running")
    db.refresh(project)
    return project_detail(db, project)


@router.post("/{research_id}/retry", response_model=ResearchDetail)
def retry_research(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> ResearchDetail:
    if project.status != "failed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only failed research can be retried")
    if not runner.retry_workflow(db, project):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Workflow is already running")
    db.refresh(project)
    return project_detail(db, project)


@router.get("/{research_id}/status")
def research_status(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> dict[str, Any]:
    db.refresh(project)
    agents = sorted(project.agents, key=lambda a: (a.agent_order, a.id))
    return {
        "id": project.id,
        "status": project.status,
        "current_stage": project.current_stage,
        "approval_status": project.approval_status,
        "revision_count": project.revision_count,
        "pending_gate": runner.pending_gate(project),
        "updated_at": project.updated_at,
        "error_message": project.error_message,
        "running": is_running(project.id),
        "agents": [AgentOut.model_validate(agent) for agent in agents],
    }


@router.get("/{research_id}/agents", response_model=list[AgentOut])
def list_agents(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> list[AgentOut]:
    return [AgentOut.model_validate(a) for a in sorted(project.agents, key=lambda a: (a.agent_order, a.id))]


@router.get("/{research_id}/agents/{agent_name}")
def agent_detail(
    agent_name: str,
    project: ResearchProject = Depends(get_owned_project),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    agent = (
        db.query(ResearchAgent)
        .filter(ResearchAgent.research_id == project.id, ResearchAgent.agent_name == agent_name)
        .order_by(ResearchAgent.id.desc())
        .first()
    )
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found for this research")
    logs = (
        db.query(ResearchLog)
        .filter(ResearchLog.research_id == project.id, ResearchLog.agent_name == agent_name)
        .order_by(ResearchLog.id.desc())
        .limit(100)
        .all()
    )
    history = [
        entry for entry in (project.state_json or {}).get("revision_history") or []
        if entry.get("target") == agent_name
    ]
    return {
        "agent": AgentOut.model_validate(agent),
        "logs": [LogOut.model_validate(log) for log in logs],
        "revision_history": history,
    }


@router.get("/{research_id}/logs", response_model=list[LogOut])
def research_logs(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> list[LogOut]:
    logs = (
        db.query(ResearchLog)
        .filter(ResearchLog.research_id == project.id)
        .order_by(ResearchLog.id.asc())
        .limit(500)
        .all()
    )
    return [LogOut.model_validate(log) for log in logs]


@router.get("/{research_id}/results", response_model=ResultsOut)
def research_results(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> ResultsOut:
    db.refresh(project)
    state = project.state_json or {}
    experiment = state.get("experiment_results") or {}
    return ResultsOut(
        research_id=project.id,
        status=project.status,
        current_stage=project.current_stage,
        approval_status=project.approval_status,
        revision_count=project.revision_count,
        research_plan=jsonable(state.get("research_plan") or {}),
        literature=jsonable(state.get("literature_results") or {}),
        data_analysis=jsonable(state.get("data_analysis_results") or {}),
        hypothesis=jsonable(state.get("hypothesis_results") or {}),
        experiment=jsonable(experiment),
        evidence_synthesis=jsonable(state.get("evidence_synthesis_results") or {}),
        critic=jsonable(state.get("critic_feedback") or {}),
        quality=jsonable(project.quality_json or state.get("quality_assessment") or {}),
        charts=jsonable(experiment.get("charts") or []),
        errors=jsonable(state.get("errors") or []),
        timestamps=jsonable(state.get("timestamps") or {}),
    )


@router.get("/{research_id}/quality")
def research_quality(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> dict[str, Any]:
    db.refresh(project)
    if project.quality_json:
        return project.quality_json
    if not project.state_json:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Quality data is not available yet")
    return assess({**project.state_json, "model_info": project.model_info})


@router.post("/{research_id}/approve", response_model=ResearchDetail)
def approve_research(
    project: ResearchProject = Depends(get_owned_project),
    payload: ApprovalRequest | None = None,
    db: Session = Depends(get_db),
) -> ResearchDetail:
    gate = payload.gate if payload else None
    note = payload.note if payload else None
    if gate is not None and gate not in {
        "research_plan",
        "hypothesis",
        "experimental_methodology",
        "final_report",
    }:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown approval gate")
    result = runner.approve_gate(db, project, gate, note)
    db.refresh(project)
    db.add(
        ResearchLog(
            research_id=project.id,
            event_type="human_approval",
            message=f"Approval recorded for '{result['gate']}'. Workflow resumed: {result['resumed']}.",
            level="info",
        )
    )
    db.commit()
    db.refresh(project)
    return project_detail(db, project)


@router.post("/{research_id}/cancel", response_model=ResearchDetail)
def cancel_research(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> ResearchDetail:
    if project.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Research is already {project.status}")
    request_cancel(db, project)
    db.refresh(project)
    return project_detail(db, project)
