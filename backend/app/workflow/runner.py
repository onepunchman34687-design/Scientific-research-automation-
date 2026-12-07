"""Background workflow execution with checkpoint persistence, retries and recovery."""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..agents.base import AgentContext, WorkflowCancelled
from ..config import get_settings
from ..database import SessionLocal
from ..llm import LLMClient
from ..models import ResearchAgent, ResearchApproval, ResearchProject
from ..services.api_keys import llm_chain
from .graph import (
    AGENT_SEQUENCE,
    AgentFailed,
    GraphRuntime,
    HumanApprovalRequired,
    build_graph,
)
from .state import AGENT_RESPONSIBILITIES, initial_state, now_iso

logger = logging.getLogger(__name__)
settings = get_settings()

_state_lock = threading.Lock()
_running: dict[int, threading.Thread] = {}

RESUME_AFTER_GATE = {
    "research_plan": "literature_review",
    "hypothesis": "experiment",
}


# ------------------------------------------------------------------ utilities
def jsonable(value: Any, depth: int = 0) -> Any:
    """Recursively convert a value into JSON-serialisable primitives."""
    if depth > 40:
        return "..."
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return None if value != value or value in (float("inf"), float("-inf")) else value
    if isinstance(value, dict):
        return {str(k): jsonable(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v, depth + 1) for v in value]
    if isinstance(value, (datetime,)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return jsonable(item(), depth + 1)
        except Exception:  # noqa: BLE001
            pass
    return str(value)


def is_running(research_id: int) -> bool:
    with _state_lock:
        thread = _running.get(research_id)
        return bool(thread and thread.is_alive())


def _register(research_id: int, thread: threading.Thread) -> None:
    with _state_lock:
        _running[research_id] = thread


def _unregister(research_id: int) -> None:
    with _state_lock:
        _running.pop(research_id, None)


def ensure_agent_rows(db: Session, project: ResearchProject) -> None:
    existing = {row.agent_name for row in project.agents}
    for order, name in enumerate(AGENT_SEQUENCE, start=1):
        if name in existing:
            continue
        db.add(
            ResearchAgent(
                research_id=project.id,
                agent_name=name,
                agent_order=order,
                responsibility=AGENT_RESPONSIBILITIES.get(name),
                execution_status="waiting",
            )
        )
    db.commit()


def load_state(project: ResearchProject) -> dict[str, Any]:
    if project.state_json:
        state = dict(project.state_json)
        state.setdefault("errors", [])
        return state
    datasets = [
        {
            "dataset_id": dataset.id,
            "original_filename": dataset.original_filename,
            "stored_filename": dataset.stored_filename,
            "file_format": dataset.file_format,
            "file_size": dataset.file_size,
            "checksum": dataset.checksum,
            "row_count": dataset.row_count,
        }
        for dataset in project.datasets
    ]
    return initial_state(
        research_id=project.id,
        research_title=project.research_title,
        research_question=project.research_question,
        research_domain=project.research_domain,
        instructions=project.instructions,
        datasets=datasets,
    )


# ------------------------------------------------------------------ execution
def start_workflow(
    research_id: int,
    *,
    resume_from: str | None = None,
    approved_gate: str | None = None,
) -> bool:
    """Launch the workflow in a daemon thread. Returns False when already running."""
    if is_running(research_id):
        return False
    thread = threading.Thread(
        target=_run,
        args=(research_id, resume_from, approved_gate),
        name=f"research-{research_id}",
        daemon=True,
    )
    _register(research_id, thread)
    thread.start()
    return True


def _run(research_id: int, resume_from: str | None, approved_gate: str | None) -> None:
    db = SessionLocal()
    try:
        project = db.get(ResearchProject, research_id)
        if project is None:
            return
        ensure_agent_rows(db, project)
        state = load_state(project)

        if resume_from:
            state["start_node"] = resume_from
            if approved_gate:
                state["approval_status"] = "approved_by_human"
            if approved_gate in ("research_plan", "hypothesis"):
                state["approval_status"] = "approved_by_human"

        if not resume_from:
            project.error_message = None
            state["execution_status"] = "running"
            state.setdefault("timestamps", {})["started_at"] = now_iso()

        project.status = "running"
        project.error_message = None
        project.current_stage = resume_from or state.get("current_stage") or "research_lead"
        state["execution_status"] = "running"
        project.state_json = jsonable(state)
        db.commit()

        # Saved keys first (active provider, then the others) with the server key
        # last; each agent prefers the provider suited to its job and fails over.
        llm = LLMClient(settings, overrides=llm_chain(db, project.user_id))
        ctx = AgentContext(db=db, project=project, settings=settings, llm=llm)
        require_approval = bool(settings.require_human_approval and not project.auto_approve)

        def gate_pending(gate: str, _node: str) -> bool:
            """A gate blocks until a human decision for that gate has been recorded."""
            if not require_approval:
                return False
            approval = (
                db.query(ResearchApproval)
                .filter(
                    ResearchApproval.research_id == project.id,
                    ResearchApproval.gate == gate,
                )
                .order_by(ResearchApproval.id.desc())
                .first()
            )
            if approval is None:
                return True
            return approval.status == "pending"

        def on_node_start(name: str, snapshot: dict[str, Any]) -> None:
            row = _agent_row(db, project.id, name)
            if row is None:
                return
            visits = int((snapshot.get("node_visits") or {}).get(name, 0))
            row.execution_status = "running"
            row.started_at = datetime.now(timezone.utc)
            row.completed_at = None
            row.error_message = None
            row.attempt = int(row.attempt or 0) + 1
            row.revision = visits
            row.input_data = {
                "research_question": snapshot.get("research_question"),
                "revision_cycle": snapshot.get("revision_count", 0),
                "upstream_keys": [k for k in ("research_plan", "literature_results", "data_analysis_results",
                                               "hypothesis_results", "experiment_results") if snapshot.get(k)],
                "note": "Full structured input is recorded in the run state checkpoint.",
            }
            project.current_stage = name
            project.state_json = jsonable(snapshot)
            db.commit()

        def on_node_success(name: str, result, snapshot: dict[str, Any]) -> None:
            row = _agent_row(db, project.id, name)
            if row is None:
                return
            row.execution_status = "completed"
            row.summary = result.summary[:2000]
            row.tools_used = list(result.tools_used)
            output = dict(result.updates)
            output.pop("final_report", None)  # stored in research_reports
            payload = json.dumps(jsonable(output))
            row.output_data = json.loads(payload) if len(payload) < 400_000 else {
                "truncated": True,
                "keys": list(output.keys()),
                "summary": result.summary,
            }
            row.completed_at = datetime.now(timezone.utc)
            db.add(row)
            db.commit()

        def on_node_failure(name: str, exc: Exception, _snapshot: dict[str, Any]) -> None:
            row = _agent_row(db, project.id, name)
            if row is None:
                return
            row.execution_status = "failed"
            row.error_message = f"{exc.__class__.__name__}: {exc}"[:2000]
            row.completed_at = datetime.now(timezone.utc)
            db.commit()

        runtime = GraphRuntime(
            ctx=ctx,
            on_node_start=on_node_start,
            on_node_success=on_node_success,
            on_node_failure=on_node_failure,
            gate_pending=gate_pending,
        )
        graph = build_graph(runtime, require_approval=require_approval)

        last_state = state
        first_chunk = True
        for chunk in graph.stream(state, stream_mode="values"):
            last_state = chunk
            if first_chunk:
                chunk["start_node"] = None
                first_chunk = False
            project.state_json = jsonable(chunk)
            project.current_stage = chunk.get("current_stage") or project.current_stage
            project.revision_count = int(chunk.get("revision_count") or 0)
            if chunk.get("approval_status"):
                project.approval_status = str(chunk["approval_status"])
            db.commit()

        final = last_state
        final["execution_status"] = "completed"
        final["start_node"] = None
        final.setdefault("timestamps", {})["completed_at"] = now_iso()
        project.state_json = jsonable(final)
        project.status = "completed"
        project.current_stage = "report"
        project.completed_at = datetime.now(timezone.utc)
        critic = final.get("critic_feedback") or {}
        project.approval_status = str(critic.get("approval_status") or final.get("approval_status") or "completed")
        project.revision_count = int(final.get("revision_count") or 0)
        existing_final = (
            db.query(ResearchApproval)
            .filter(
                ResearchApproval.research_id == project.id,
                ResearchApproval.gate == "final_report",
                ResearchApproval.status == "pending",
            )
            .one_or_none()
        )
        if existing_final is None:
            db.add(
                ResearchApproval(
                    research_id=project.id,
                    gate="final_report",
                    status="pending",
                    note="Final report generated; human review has not been recorded yet.",
                )
            )
        db.commit()
        ctx.log("Research workflow completed", agent=None, event_type="workflow_completed")
        db.commit()

    except HumanApprovalRequired as pause:
        try:
            project.status = "awaiting_approval"
            project.current_stage = pause.gate
            existing = (
                db.query(ResearchApproval)
                .filter(
                    ResearchApproval.research_id == project.id,
                    ResearchApproval.gate == pause.gate,
                    ResearchApproval.status == "pending",
                )
                .one_or_none()
            )
            if existing is None:
                db.add(ResearchApproval(research_id=project.id, gate=pause.gate, status="pending"))
            project.approval_status = "awaiting_human_approval"
            if project.state_json:
                state = dict(project.state_json)
                state["current_stage"] = pause.node
                state["approval_status"] = "awaiting_human_approval"
                state["start_node"] = None
                project.state_json = jsonable(state)
            db.commit()
            db.add(project)
            # A log entry documents the pause for the UI timeline.
            _log(db, project.id, "human_review", f"Workflow paused for human approval: {pause.gate}", "warning")
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
    except WorkflowCancelled:
        _finalise(db, research_id, status="cancelled", message="Cancelled by user", stage="cancelled")
    except AgentFailed as failure:
        _finalise(db, research_id, status="failed", message=failure.message, stage=failure.node, failed_node=failure.node)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Workflow failure for research %s", research_id)
        current = None
        try:
            current = (project.state_json or {}).get("current_stage")
        except Exception:  # noqa: BLE001
            current = None
        _finalise(db, research_id, status="failed", message=f"{exc.__class__.__name__}: {exc}", stage=current)
    finally:
        db.close()
        _unregister(research_id)


def _agent_row(db: Session, research_id: int, name: str) -> ResearchAgent | None:
    return (
        db.query(ResearchAgent)
        .filter(ResearchAgent.research_id == research_id, ResearchAgent.agent_name == name)
        .order_by(ResearchAgent.id.desc())
        .first()
    )


def _log(db: Session, research_id: int, event_type: str, message: str, level: str = "info") -> None:
    from ..models import ResearchLog

    db.add(
        ResearchLog(
            research_id=research_id,
            agent_name=None,
            event_type=event_type,
            level=level,
            message=message,
        )
    )


def _finalise(db: Session, research_id: int, *, status: str, message: str, stage: str | None,
              failed_node: str | None = None) -> None:
    try:
        db.rollback()
        project = db.get(ResearchProject, research_id)
        if project is None:
            return
        project.status = status
        project.error_message = message[:2000]
        project.current_stage = stage
        state = dict(project.state_json or {})
        state["execution_status"] = status
        if failed_node:
            state["start_node"] = failed_node
            state["failed_node"] = failed_node
        project.state_json = jsonable(state)
        db.add(project)
        _log(db, research_id, f"workflow_{status}", message, "error" if status == "failed" else "info")
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


# ------------------------------------------------------------------ control
def request_cancel(db: Session, project: ResearchProject) -> None:
    project.cancel_requested = True
    if project.status in {"draft", "awaiting_approval", "failed"}:
        project.status = "cancelled"
    db.add(project)
    db.commit()


def approve_gate(db: Session, project: ResearchProject, gate: str | None, note: str | None) -> dict[str, Any]:
    """Record a human approval decision and resume the workflow when a gate blocked it."""
    pending = (
        db.query(ResearchApproval)
        .filter(ResearchApproval.research_id == project.id, ResearchApproval.status == "pending")
        .order_by(ResearchApproval.id.desc())
        .first()
    )
    if gate is None and pending is None:
        gate = "final_report"
    target_gate = gate or (pending.gate if pending else "final_report")

    approval = pending if pending and pending.gate == target_gate else None
    if approval is None:
        approval = (
            db.query(ResearchApproval)
            .filter(ResearchApproval.research_id == project.id, ResearchApproval.gate == target_gate)
            .order_by(ResearchApproval.id.desc())
            .first()
        )
    if approval is None:
        approval = ResearchApproval(research_id=project.id, gate=target_gate)
        db.add(approval)
    approval.status = "approved"
    approval.note = (note or "")[:2000] or "Approved by human reviewer"
    approval.decided_at = datetime.now(timezone.utc)
    db.add(approval)

    resumable = project.status == "awaiting_approval" and target_gate in RESUME_AFTER_GATE
    project.approval_status = "approved_by_human"
    if resumable:
        project.status = "running"
    elif project.status == "awaiting_approval":
        project.status = "completed" if target_gate == "final_report" else project.status
    state = dict(project.state_json or {})
    state["approval_status"] = "approved_by_human"
    state["execution_status"] = "running" if resumable else state.get("execution_status", "completed")
    project.state_json = jsonable(state)
    db.add(project)
    _log(db, project.id, "human_approved", f"Human approval recorded for gate '{target_gate}'.")
    db.commit()

    resumed = False
    if resumable and not project.cancel_requested:
        resumed = start_workflow(
            project.id,
            resume_from=RESUME_AFTER_GATE[target_gate],
            approved_gate=target_gate,
        )
    return {"gate": target_gate, "resumed": resumed, "status": project.status}


def retry_workflow(db: Session, project: ResearchProject) -> bool:
    if is_running(project.id):
        return False
    state = dict(project.state_json or {})
    resume_from = state.get("failed_node") or state.get("current_stage") or "research_lead"
    if resume_from not in AGENT_SEQUENCE:
        resume_from = "research_lead"
    project.error_message = None
    project.status = "running"
    db.add(project)
    db.commit()
    return start_workflow(project.id, resume_from=resume_from)


def pending_gate(project: ResearchProject) -> str | None:
    for approval in project.approvals or []:
        if approval.status == "pending":
            return approval.gate
    return None


def gate_label(gate: str) -> str:
    return {
        "research_plan": "Research plan approval",
        "hypothesis": "Hypothesis approval",
        "experimental_methodology": "Experimental methodology approval",
        "final_report": "Final report review",
    }.get(gate, gate.replace("_", " ").title())


def approvals_map(project: ResearchProject) -> list[dict[str, Any]]:
    return [
        {
            "id": approval.id,
            "gate": approval.gate,
            "label": gate_label(approval.gate),
            "status": approval.status,
            "note": approval.note,
            "created_at": approval.created_at,
            "decided_at": approval.decided_at,
        }
        for approval in project.approvals
    ]
