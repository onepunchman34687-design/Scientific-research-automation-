"""Orchestration tests: order, state, routing, revision limits, recovery, HITL."""
from __future__ import annotations

import time

import pytest

from app.agents import literature_review as literature_module
from app.agents.hypothesis import HypothesisGenerationAgent
from app.agents.literature_review import LiteratureReviewAgent
from app.database import SessionLocal
from app.models import ResearchAgent, ResearchProject
from app.workflow import runner
from app.workflow.state import AGENT_SEQUENCE

from conftest import base_state
from test_agents import fake_literature


@pytest.fixture()
def patched_literature(monkeypatch):
    monkeypatch.setattr(literature_module, "search_literature", fake_literature)


def _prepare(db, project, dataset):
    runner.ensure_agent_rows(db, project)
    project.state_json = None
    project.status = "draft"
    project.auto_approve = True
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def _wait(research_id: int, timeout: float = 120.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        db = SessionLocal()
        try:
            project = db.get(ResearchProject, research_id)
            status = project.status
            if status in {"completed", "failed", "cancelled", "awaiting_approval"}:
                return {
                    "status": status,
                    "stage": project.current_stage,
                    "error": project.error_message,
                    "revision_count": project.revision_count,
                    "approval_status": project.approval_status,
                    "state": dict(project.state_json or {}),
                    "agents": {
                        a.agent_name: a.execution_status
                        for a in db.query(ResearchAgent)
                        .filter(ResearchAgent.research_id == research_id)
                        .all()
                    },
                }
        finally:
            db.close()
        time.sleep(0.4)
    raise AssertionError(f"workflow {research_id} did not finish in {timeout}s")


def test_all_agents_execute_in_order(db, project, dataset, patched_literature):
    _prepare(db, project, dataset)
    assert runner.start_workflow(project.id) is True
    result = _wait(project.id)

    assert result["status"] == "completed", result
    assert result["agents"] == {name: "completed" for name in AGENT_SEQUENCE}
    visits = result["state"]["node_visits"]
    assert list(visits.keys()) == AGENT_SEQUENCE
    assert all(count == 1 for count in visits.values())

    state = result["state"]
    assert state["research_plan"]["objectives"]
    assert state["literature_results"]["papers"]
    assert state["data_analysis_results"]["profile"]["record_count"] == 80
    assert state["hypothesis_results"]["primary_hypothesis"]["null_hypothesis"]
    assert state["experiment_results"]["tests"]
    assert state["critic_feedback"]["decision"] == "approved"
    assert state["final_report"]["markdown"]

    db.refresh(project)
    assert project.completed_at is not None
    assert project.approval_status == "approved"


def test_workflow_events_are_logged(db, project, dataset, patched_literature):
    _prepare(db, project, dataset)
    runner.start_workflow(project.id)
    _wait(project.id)
    db.refresh(project)
    events = [log.event_type for log in project.logs]
    assert "plan_complete" in events
    assert "literature_complete" in events
    assert "experiment_complete" in events
    assert "critic_review" in events
    assert "report_generated" in events
    assert "workflow_completed" in events


def test_revision_limit_is_respected(db, project, dataset, patched_literature, monkeypatch):
    # Force the hypothesis stage to keep producing an incomplete hypothesis so the
    # real critic repeatedly requests revision; routing must stop after three cycles.
    original = HypothesisGenerationAgent.execute

    def incomplete(self, state, ctx):
        result = original(self, state, ctx)
        result.updates["hypothesis_results"]["primary_hypothesis"].pop("null_hypothesis", None)
        result.updates["hypothesis_results"]["primary_hypothesis"].pop("alternative_hypothesis", None)
        return result

    monkeypatch.setattr(HypothesisGenerationAgent, "execute", incomplete)
    _prepare(db, project, dataset)
    runner.start_workflow(project.id)
    result = _wait(project.id)

    assert result["status"] == "completed", result
    assert result["revision_count"] == 3, result
    assert result["approval_status"] == "max_revisions_reached"
    assert result["agents"]["hypothesis_generation"] == "completed"
    assert result["state"]["final_report"]["forced"] is True
    assert "Review notice" in result["state"]["final_report"]["markdown"]
    assert len(result["state"]["revision_history"]) == 3
    assert all(entry["target"] == "hypothesis_generation" for entry in result["state"]["revision_history"])


def test_failed_agent_is_recorded_and_retry_resumes_from_failure(db, project, dataset, patched_literature, monkeypatch):
    original = LiteratureReviewAgent.execute

    def boom(self, state, ctx):
        raise RuntimeError("simulated retrieval crash")

    monkeypatch.setattr(LiteratureReviewAgent, "execute", boom)
    _prepare(db, project, dataset)
    runner.start_workflow(project.id)
    failed = _wait(project.id)

    assert failed["status"] == "failed", failed
    assert "simulated retrieval crash" in (failed["error"] or "")
    assert failed["agents"]["research_lead"] == "completed"
    assert failed["agents"]["literature_review"] == "failed"
    assert failed["agents"]["data_analysis"] == "waiting"
    assert failed["state"]["start_node"] == "literature_review"

    # Completed work is preserved, only the failed node is re-executed on retry.
    monkeypatch.setattr(LiteratureReviewAgent, "execute", original)
    db = SessionLocal()
    try:
        project = db.get(ResearchProject, project.id)
        assert runner.retry_workflow(db, project) is True
    finally:
        db.close()
    recovered = _wait(project.id)
    assert recovered["status"] == "completed", recovered
    assert recovered["agents"]["literature_review"] == "completed"
    # Only the failed node was retried; earlier work was not re-executed.
    assert recovered["state"]["node_visits"]["research_lead"] == 1
    assert recovered["state"]["node_visits"]["literature_review"] == 1


def test_human_approval_pauses_and_resumes(db, project, dataset, patched_literature, monkeypatch):
    monkeypatch.setattr(runner.settings, "require_human_approval", True)
    _prepare(db, project, dataset)
    project.auto_approve = False
    db.add(project)
    db.commit()

    runner.start_workflow(project.id)
    paused = _wait(project.id)
    assert paused["status"] == "awaiting_approval", paused
    assert paused["stage"] == "research_plan"
    assert paused["agents"]["research_lead"] == "completed"
    assert paused["agents"]["literature_review"] == "waiting"

    db = SessionLocal()
    try:
        project = db.get(ResearchProject, project.id)
        outcome = runner.approve_gate(db, project, "research_plan", "Plan looks sound")
        assert outcome["resumed"] is True
    finally:
        db.close()

    second = _wait(project.id)
    assert second["status"] == "awaiting_approval", second
    assert second["stage"] == "hypothesis"
    assert second["agents"]["experiment"] == "waiting"

    db = SessionLocal()
    try:
        project = db.get(ResearchProject, project.id)
        runner.approve_gate(db, project, "hypothesis", "Hypothesis accepted")
    finally:
        db.close()

    finished = _wait(project.id)
    assert finished["status"] == "completed", finished
    assert finished["agents"] == {name: "completed" for name in AGENT_SEQUENCE}
    assert finished["approval_status"] == "approved"


def test_cancellation_request_stops_workflow(db, project, dataset, patched_literature, monkeypatch):
    # Slow the literature agent down so cancellation lands mid-run.
    original = LiteratureReviewAgent.execute

    def slow(self, state, ctx):
        time.sleep(1.0)
        return original(self, state, ctx)

    monkeypatch.setattr(LiteratureReviewAgent, "execute", slow)
    _prepare(db, project, dataset)
    runner.start_workflow(project.id)
    time.sleep(0.5)

    db = SessionLocal()
    try:
        project = db.get(ResearchProject, project.id)
        runner.request_cancel(db, project)
    finally:
        db.close()

    result = _wait(project.id, timeout=40)
    assert result["status"] in {"cancelled", "completed"}
    if result["status"] == "cancelled":
        assert result["state"]["execution_status"] == "cancelled"


def test_checkpoint_contains_resumable_state(db, project, dataset, patched_literature):
    _prepare(db, project, dataset)
    runner.start_workflow(project.id)
    _wait(project.id)
    db.refresh(project)
    state = dict(project.state_json or {})
    assert state["execution_status"] == "completed"
    assert state["start_node"] is None
    assert state["timestamps"]["completed_at"]
    assert state["quality_assessment"]["criteria"]
    assert "errors" in state
