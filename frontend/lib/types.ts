export type AgentStatus = "waiting" | "running" | "completed" | "failed" | "needs_revision";

export interface User {
  id: number;
  username: string;
  email: string;
  created_at: string;
}

export interface Agent {
  id: number;
  agent_name: string;
  agent_order: number;
  responsibility: string | null;
  execution_status: AgentStatus | string;
  summary: string | null;
  tools_used: string[] | null;
  error_message: string | null;
  attempt: number;
  revision: number;
  started_at: string | null;
  completed_at: string | null;
  input_data?: Record<string, unknown> | null;
  output_data?: Record<string, unknown> | null;
}

export interface DatasetMeta {
  id: number;
  original_filename: string;
  file_format: string;
  file_size: number;
  row_count: number | null;
  column_count: number | null;
  columns_json: { name: string; dtype: string; non_null: number; unique: number }[] | null;
  uploaded_at: string;
}

export interface Paper {
  id: number;
  title: string;
  authors: string | null;
  publication_year: number | null;
  doi: string | null;
  source_url: string | null;
  abstract: string | null;
  source_api: string | null;
  cited_by_count: number | null;
  relevance_metadata: Record<string, unknown> | null;
}

export interface Approval {
  id: number;
  gate: string;
  label: string | null;
  status: string;
  note: string | null;
  created_at: string;
  decided_at: string | null;
}

export interface ProjectSummary {
  id: number;
  research_title: string;
  research_question: string;
  research_domain: string | null;
  status: string;
  current_stage: string | null;
  approval_status: string;
  revision_count: number;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  error_message: string | null;
}

export interface ProjectDetail extends ProjectSummary {
  instructions: string | null;
  auto_approve: boolean;
  quality_json: Quality | null;
  model_info: Record<string, unknown> | null;
  agents: Agent[];
  datasets: DatasetMeta[];
  papers: Paper[];
  experiments: {
    id: number;
    experiment_name: string;
    methodology: string | null;
    results: Record<string, unknown> | null;
    statistical_metrics: Record<string, unknown> | null;
    charts: { title: string; filename: string; url: string }[] | null;
    created_at: string;
  }[];
  approvals: Approval[];
  has_report: boolean;
  pending_gate: string | null;
}

export interface DashboardStats {
  total: number;
  completed: number;
  active: number;
  awaiting_approval: number;
  failed: number;
  draft: number;
  papers_retrieved: number;
  reports_generated: number;
  total_revisions: number;
  recent: ProjectSummary[];
  status_breakdown: { status: string; count: number }[];
}

export interface QualityCriterion {
  key: string;
  label: string;
  score: number | null;
  level: string;
  explanation: string;
  evidence: Record<string, unknown>;
}

export interface Quality {
  overall: { score: number | null; level: string; method: string; criteria_assessed: number; criteria_total: number };
  criteria: QualityCriterion[];
  disclaimer: string;
}

export interface StatusPayload {
  id: number;
  status: string;
  current_stage: string | null;
  approval_status: string;
  revision_count: number;
  pending_gate: string | null;
  updated_at: string;
  error_message: string | null;
  running: boolean;
  agents: Agent[];
}

export interface Chart {
  id: string;
  title: string;
  type: string;
  filename: string;
  url: string;
  description: string;
  alt_text: string;
}

export interface Results {
  research_id: number;
  status: string;
  current_stage: string | null;
  approval_status: string;
  revision_count: number;
  research_plan: Record<string, any>;
  literature: Record<string, any>;
  data_analysis: Record<string, any>;
  hypothesis: Record<string, any>;
  experiment: Record<string, any>;
  evidence_synthesis: Record<string, any>;
  critic: Record<string, any>;
  quality: Quality | Record<string, never>;
  charts: Chart[];
  errors: { agent?: string; stage?: string; message: string; severity?: string }[];
  timestamps: Record<string, string>;
}

export interface Report {
  id: number;
  research_id: number;
  report_content: string;
  pdf_path: string | null;
  markdown_path: string | null;
  generated_at: string;
}

export interface LogEntry {
  id: number;
  agent_name: string | null;
  event_type: string;
  level: string;
  message: string;
  timestamp: string;
}

export interface AgentDetail {
  agent: Agent;
  logs: LogEntry[];
  revision_history: { cycle: number; target: string; issues: string[]; at: string }[];
}
