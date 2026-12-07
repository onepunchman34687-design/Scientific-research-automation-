"""Server-Sent Events stream for live workflow progress."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..database import SessionLocal, get_db
from ..deps import get_owned_project
from ..models import ResearchProject
from ..schemas import AgentOut

router = APIRouter(prefix="/api/research", tags=["events"])

TERMINAL = {"completed", "failed", "cancelled", "awaiting_approval"}
MAX_SECONDS = 240


def _serialise(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _snapshot(db: Session, research_id: int) -> dict:
    project = db.get(ResearchProject, research_id)
    if project is None:
        return {"status": "deleted"}
    agents = sorted(project.agents, key=lambda a: (a.agent_order, a.id))
    return {
        "research_id": project.id,
        "status": project.status,
        "current_stage": project.current_stage,
        "approval_status": project.approval_status,
        "revision_count": project.revision_count,
        "error_message": project.error_message,
        "updated_at": _serialise(project.updated_at),
        "pending_gate": next((a.gate for a in project.approvals if a.status == "pending"), None),
        "agents": [AgentOut.model_validate(agent).model_dump(mode="json") for agent in agents],
        "logs": [
            {
                "agent": log.agent_name,
                "event": log.event_type,
                "level": log.level,
                "message": log.message,
                "at": _serialise(log.timestamp),
            }
            for log in project.logs[-8:]
        ],
    }


@router.get("/{research_id}/events")
async def research_events(
    request: Request,
    project: ResearchProject = Depends(get_owned_project),
):
    research_id = project.id

    async def generator():
        elapsed = 0.0
        previous = None
        while True:
            if await request.is_disconnected():
                break
            db = SessionLocal()
            try:
                snapshot = _snapshot(db, research_id)
            finally:
                db.close()
            payload = json.dumps(snapshot)
            if payload != previous:
                yield f"event: progress\ndata: {payload}\n\n"
                previous = payload
            else:
                yield ": keep-alive\n\n"
            if snapshot.get("status") in TERMINAL:
                yield f"event: done\ndata: {json.dumps({'status': snapshot.get('status')})}\n\n"
                break
            if elapsed >= MAX_SECONDS:
                yield "event: timeout\ndata: {}\n\n"
                break
            await asyncio.sleep(1.2)
            elapsed += 1.2

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
