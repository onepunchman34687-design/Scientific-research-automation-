"""LangGraph StateGraph wiring the seven agents with approval and revision routing."""
from __future__ import annotations

from typing import Any, Callable

from langgraph.graph import END, StateGraph

from ..agents.base import AgentContext, AgentResult, BaseAgent, WorkflowCancelled
from ..agents.critic import CriticAgent
from ..agents.data_analysis import DataAnalysisAgent
from ..agents.evidence_synthesis import EvidenceSynthesisAgent
from ..agents.experiment import ExperimentAgent
from ..agents.hypothesis import HypothesisGenerationAgent
from ..agents.literature_review import LiteratureReviewAgent
from ..agents.report import ReportAgent
from ..agents.research_lead import ResearchLeadAgent
from .state import AGENT_SEQUENCE, ResearchState

NODE_AGENTS: dict[str, BaseAgent] = {
    "research_lead": ResearchLeadAgent(),
    "literature_review": LiteratureReviewAgent(),
    "data_analysis": DataAnalysisAgent(),
    "evidence_synthesis": EvidenceSynthesisAgent(),
    "hypothesis_generation": HypothesisGenerationAgent(),
    "experiment": ExperimentAgent(),
    "critic": CriticAgent(),
    "report": ReportAgent(),
}

APPROVAL_GATES = {
    "research_lead": "research_plan",
    "hypothesis_generation": "hypothesis",
}


class HumanApprovalRequired(Exception):
    """Raised by the approval gate node so the runner can pause and checkpoint."""

    def __init__(self, gate: str, node: str) -> None:
        super().__init__(f"Human approval required for '{gate}'")
        self.gate = gate
        self.node = node


class AgentFailed(Exception):
    def __init__(self, node: str, message: str) -> None:
        super().__init__(message)
        self.node = node
        self.message = message


class GraphRuntime:
    """Callbacks used by graph nodes to record execution state in the database."""

    def __init__(
        self,
        *,
        ctx: AgentContext,
        on_node_start: Callable[[str, dict[str, Any]], None],
        on_node_success: Callable[[str, AgentResult, dict[str, Any]], None],
        on_node_failure: Callable[[str, Exception, dict[str, Any]], None],
        gate_pending: Callable[[str, str], bool],
    ) -> None:
        self.ctx = ctx
        self.on_node_start = on_node_start
        self.on_node_success = on_node_success
        self.on_node_failure = on_node_failure
        self.gate_pending = gate_pending


def _make_node(name: str, runtime: GraphRuntime):
    agent = NODE_AGENTS[name]

    def node(state: dict[str, Any]) -> dict[str, Any]:
        runtime.ctx.check_cancelled()
        # Put this agent's preferred provider first in the failover chain.
        runtime.ctx.llm.use_role(name)
        visits = dict(state.get("node_visits") or {})
        visits[name] = visits.get(name, 0) + 1
        runtime.on_node_start(name, state)
        try:
            result = agent.execute(state, runtime.ctx)
        except (WorkflowCancelled, HumanApprovalRequired):
            raise
        except Exception as exc:  # noqa: BLE001 - recoverable at the runner level
            runtime.on_node_failure(name, exc, state)
            raise AgentFailed(name, f"{agent.label} failed: {exc}") from exc

        merged = dict(result.updates)
        merged["node_visits"] = visits
        merged["current_stage"] = name
        merged["timestamps"] = {**(state.get("timestamps") or {}), f"{name}_completed": result.updates.get(
            "completed_at", ""
        ) or ""}
        runtime.on_node_success(name, result, state)
        return merged

    return node


def _entry_router(state: dict[str, Any]) -> str:
    start = state.get("start_node") or "research_lead"
    if start not in NODE_AGENTS:
        start = "research_lead"
    return start


def critic_router(state: dict[str, Any]) -> str:
    feedback = state.get("critic_feedback") or {}
    target = feedback.get("revision_target")
    if feedback.get("decision") == "approved":
        return "report"
    if not feedback.get("can_revise") or not target or target not in NODE_AGENTS or target in ("report", "critic"):
        return "report"
    return target


def build_graph(runtime: GraphRuntime, *, require_approval: bool):
    """Compile the LangGraph workflow with conditional approval and revision edges."""
    workflow = StateGraph(ResearchState)

    for name in AGENT_SEQUENCE:
        workflow.add_node(name, _make_node(name, runtime))

    def gate_node_for(node: str):
        gate = APPROVAL_GATES[node]

        def gate_node(state: dict[str, Any]) -> dict[str, Any]:
            raise HumanApprovalRequired(gate, node)
        return gate_node

    workflow.add_node("approval_gate_plan", gate_node_for("research_lead"))
    workflow.add_node("approval_gate_hypothesis", gate_node_for("hypothesis_generation"))

    workflow.set_conditional_entry_point(_entry_router, {**{n: n for n in NODE_AGENTS}, "approval_gate_plan": "approval_gate_plan"})

    def lead_router(state: dict[str, Any]) -> str:
        if require_approval and runtime.gate_pending("research_plan", "research_lead"):
            return "approval_gate_plan"
        return "literature_review"

    def hypothesis_router(state: dict[str, Any]) -> str:
        if require_approval and runtime.gate_pending("hypothesis", "hypothesis_generation"):
            return "approval_gate_hypothesis"
        return "experiment"

    workflow.add_conditional_edges(
        "research_lead", lead_router, {"literature_review": "literature_review", "approval_gate_plan": "approval_gate_plan"}
    )
    workflow.add_edge("literature_review", "data_analysis")
    workflow.add_edge("data_analysis", "hypothesis_generation")
    workflow.add_conditional_edges(
        "hypothesis_generation",
        hypothesis_router,
        {"experiment": "experiment", "approval_gate_hypothesis": "approval_gate_hypothesis"},
    )
    workflow.add_edge("experiment", "evidence_synthesis")
    workflow.add_edge("evidence_synthesis", "critic")
    workflow.add_conditional_edges(
        "critic",
        critic_router,
        {**{n: n for n in NODE_AGENTS if n != "critic"}, END: END},
    )
    workflow.add_edge("report", END)

    return workflow.compile()
