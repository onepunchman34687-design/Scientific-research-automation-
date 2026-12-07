"""Pydantic request/response models."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


# ---------------------------------------------------------------- auth
class UserRegister(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    email: EmailStr
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------------------------------------------------------------- research
class ResearchCreate(BaseModel):
    research_title: str | None = Field(default=None, max_length=500)
    research_question: str = Field(min_length=10, max_length=5000)
    research_domain: str | None = Field(default=None, max_length=120)
    instructions: str | None = Field(default=None, max_length=5000)
    auto_approve: bool = False

    @field_validator("research_question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 10:
            raise ValueError("Research question must contain at least 10 non-space characters")
        return value

    @field_validator("research_title", "research_domain", "instructions")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    agent_name: str
    agent_order: int
    responsibility: str | None
    execution_status: str
    summary: str | None
    tools_used: list[str] | None
    error_message: str | None
    attempt: int
    revision: int
    started_at: datetime | None
    completed_at: datetime | None
    input_data: dict[str, Any] | None = None
    output_data: dict[str, Any] | None = None


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    original_filename: str
    file_format: str
    file_size: int
    row_count: int | None
    column_count: int | None
    columns_json: list[dict[str, Any]] | None
    uploaded_at: datetime


class PaperOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    authors: str | None
    publication_year: int | None
    doi: str | None
    source_url: str | None
    abstract: str | None
    source_api: str | None
    cited_by_count: int | None
    relevance_metadata: dict[str, Any] | None


class ExperimentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    experiment_name: str
    methodology: str | None
    results: dict[str, Any] | None
    statistical_metrics: dict[str, Any] | None
    charts: list[dict[str, Any]] | None
    created_at: datetime


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    research_id: int
    report_content: str
    pdf_path: str | None
    markdown_path: str | None
    generated_at: datetime


class LogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    agent_name: str | None
    event_type: str
    level: str
    message: str
    timestamp: datetime


class ResearchSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    research_title: str
    research_question: str
    research_domain: str | None
    status: str
    current_stage: str | None
    approval_status: str
    revision_count: int
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    error_message: str | None


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    gate: str
    label: str | None = None
    status: str
    note: str | None
    created_at: datetime
    decided_at: datetime | None


class ResearchDetail(ResearchSummary):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())
    instructions: str | None
    auto_approve: bool
    quality_json: dict[str, Any] | None
    model_info: dict[str, Any] | None
    agents: list[AgentOut] = Field(default_factory=list)
    datasets: list[DatasetOut] = Field(default_factory=list)
    papers: list[PaperOut] = Field(default_factory=list)
    experiments: list[ExperimentOut] = Field(default_factory=list)
    approvals: list[ApprovalOut] = Field(default_factory=list)
    has_report: bool = False
    pending_gate: str | None = None


class ResultsOut(BaseModel):
    research_id: int
    status: str
    current_stage: str | None
    approval_status: str
    revision_count: int
    research_plan: dict[str, Any] = Field(default_factory=dict)
    literature: dict[str, Any] = Field(default_factory=dict)
    data_analysis: dict[str, Any] = Field(default_factory=dict)
    hypothesis: dict[str, Any] = Field(default_factory=dict)
    experiment: dict[str, Any] = Field(default_factory=dict)
    evidence_synthesis: dict[str, Any] = Field(default_factory=dict)
    critic: dict[str, Any] = Field(default_factory=dict)
    quality: dict[str, Any] = Field(default_factory=dict)
    charts: list[dict[str, Any]] = Field(default_factory=list)
    errors: list[dict[str, Any]] = Field(default_factory=list)
    timestamps: dict[str, str] = Field(default_factory=dict)


class DashboardStats(BaseModel):
    total: int
    completed: int
    active: int
    awaiting_approval: int
    failed: int
    draft: int
    papers_retrieved: int
    reports_generated: int
    total_revisions: int
    recent: list[ResearchSummary]
    status_breakdown: list[dict[str, Any]]



class ApprovalRequest(BaseModel):
    gate: Literal["research_plan", "hypothesis", "experimental_methodology", "final_report"] | None = None
    note: str | None = Field(default=None, max_length=2000)


class StatusOut(BaseModel):
    id: int
    status: str
    current_stage: str | None
    approval_status: str
    revision_count: int
    pending_gate: str | None = None
    agents: list[AgentOut] = []
    updated_at: datetime
    error_message: str | None = None


class QualityOut(BaseModel):
    research_id: int
    overall: dict[str, Any]
    criteria: list[dict[str, Any]]
    disclaimer: str


class LLMApiKeyIn(BaseModel):
    provider: str = Field(min_length=1, max_length=32)
    api_key: str = Field(min_length=8, max_length=512)
    base_url: str | None = Field(default=None, max_length=255)
    model: str | None = Field(default=None, max_length=160)

    @field_validator("api_key")
    @classmethod
    def _key_not_blank(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 8:
            raise ValueError("API key looks too short")
        return value

    @field_validator("base_url", "model")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class LLMEngineOut(BaseModel):
    mode: str
    provider: str
    model: str | None
    credential_source: str


class LLMApiKeyOut(BaseModel):
    provider: str
    base_url: str
    model: str
    key_hint: str | None = None
    is_active: bool = False
    updated_at: datetime | None = None


class LLMAgentRoute(BaseModel):
    agent: str
    label: str
    provider: str
    provider_label: str


class LLMApiSettingsOut(BaseModel):
    keys: list[LLMApiKeyOut] = Field(default_factory=list)
    engine: LLMEngineOut
    server_default_configured: bool = False
    providers: list[dict[str, str]] = Field(default_factory=list)
    routing: list[LLMAgentRoute] = Field(default_factory=list)


class LLMApiTestOut(BaseModel):
    ok: bool
    model: str | None = None
    latency_ms: int | None = None
    detail: str | None = None


class CompareOut(BaseModel):
    left: ResearchSummary
    right: ResearchSummary
    agents: dict[str, list[AgentOut]]
    highlight: dict[str, Any]
