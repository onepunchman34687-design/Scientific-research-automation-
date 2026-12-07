"""Agent framework shared by the seven research agents."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..config import Settings
from ..llm import LLMClient
from ..models import ResearchLog, ResearchProject
from ..workflow.state import AGENT_LABELS, AGENT_RESPONSIBILITIES, now_iso


class WorkflowCancelled(Exception):
    """Raised when a user requests cancellation of a running workflow."""


@dataclass
class AgentResult:
    updates: dict[str, Any]
    summary: str
    tools_used: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class AgentContext:
    """Runtime services handed to an agent: storage paths, DB session, LLM, logging."""

    def __init__(
        self,
        *,
        db: Session,
        project: ResearchProject,
        settings: Settings,
        llm: LLMClient,
    ) -> None:
        self.db = db
        self.project = project
        self.settings = settings
        self.llm = llm

    def log(self, message: str, *, agent: str | None = None, event_type: str = "info", level: str = "info") -> None:
        self.db.add(
            ResearchLog(
                research_id=self.project.id,
                agent_name=agent,
                event_type=event_type,
                level=level,
                message=message[:4000],
            )
        )

    def check_cancelled(self) -> None:
        self.db.refresh(self.project, attribute_names=["cancel_requested", "status"])
        if self.project.cancel_requested or self.project.status == "cancelled":
            raise WorkflowCancelled("Research run cancelled by user request")


class BaseAgent:
    name: str = "agent"
    responsibility: str = ""
    tools: list[str] = []
    label: str = ""

    def __init__(self) -> None:
        if not self.responsibility:
            self.responsibility = AGENT_RESPONSIBILITIES.get(self.name, "")
        self.label = AGENT_LABELS.get(self.name, self.name.replace("_", " ").title())

    def execute(self, state: dict[str, Any], ctx: AgentContext) -> AgentResult:  # pragma: no cover - interface
        raise NotImplementedError

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def engine_of(result: Any, fallback: str = "deterministic-rules") -> str:
        return getattr(result, "engine", None) or fallback

    @staticmethod
    def stamp() -> str:
        return now_iso()

    def _narrative(
        self,
        ctx: AgentContext,
        *,
        system: str,
        prompt: str,
        json_mode: bool = False,
    ) -> tuple[Any, str]:
        """Ask the LLM for narrative text; returns (result_or_None, engine_label)."""
        if json_mode:
            response = ctx.llm.complete_json(system, prompt)
            if response is None:
                return None, "deterministic-rules"
            try:
                import json

                return json.loads(response.text), response.engine
            except Exception:  # noqa: BLE001
                return None, "deterministic-rules"
        response = ctx.llm.complete(system, prompt)
        if response is None:
            return None, "deterministic-rules"
        return response.text, response.engine


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
