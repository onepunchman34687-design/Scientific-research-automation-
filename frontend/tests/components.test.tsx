import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AgentCard } from "@/components/AgentCard";
import { MarkdownReport, reportHeadings } from "@/components/MarkdownReport";
import { Pipeline } from "@/components/Pipeline";
import { StatusBadge } from "@/components/ui";
import { formatDuration } from "@/lib/api";
import type { Agent } from "@/lib/types";

function agent(overrides: Partial<Agent> = {}): Agent {
  return {
    id: 1,
    agent_name: "research_lead",
    agent_order: 1,
    responsibility: "Scopes the question into objectives and a task plan.",
    execution_status: "completed",
    summary: "Scoped the question with 4 objectives.",
    tools_used: ["domain classifier"],
    error_message: null,
    attempt: 1,
    revision: 0,
    started_at: new Date(Date.now() - 5000).toISOString(),
    completed_at: new Date().toISOString(),
    ...overrides,
  };
}

describe("StatusBadge", () => {
  it("renders a readable label for backend statuses", () => {
    render(<StatusBadge status="awaiting_approval" />);
    expect(screen.getByText(/awaiting approval/i)).toBeInTheDocument();
  });

  it("falls back to a humanised unknown status", () => {
    render(<StatusBadge status="needs_revision" />);
    expect(screen.getByText(/needs revision/i)).toBeInTheDocument();
  });
});

describe("AgentCard", () => {
  it("shows the real agent summary and status", () => {
    render(<AgentCard agent={agent()} onInspect={() => undefined} />);
    expect(screen.getByText("Research Lead")).toBeInTheDocument();
    expect(screen.getByText(/Scoped the question with 4 objectives/)).toBeInTheDocument();
    expect(screen.getByText(/completed/i)).toBeInTheDocument();
  });

  it("surfaces agent errors instead of a summary", () => {
    render(
      <AgentCard
        agent={agent({ execution_status: "failed", error_message: "simulated retrieval crash" })}
        onInspect={() => undefined}
      />,
    );
    expect(screen.getByText(/simulated retrieval crash/)).toBeInTheDocument();
  });

  it("opens the inspector for that agent", () => {
    const onInspect = vi.fn();
    render(<AgentCard agent={agent()} onInspect={onInspect} />);
    fireEvent.click(screen.getByRole("button", { name: /inspect/i }));
    expect(onInspect).toHaveBeenCalledWith("research_lead");
  });
});

describe("Pipeline", () => {
  it("reflects backend execution state rather than fixed progress", () => {
    const agents = [
      agent({ agent_name: "research_lead", agent_order: 1, execution_status: "completed" }),
      agent({ agent_name: "literature_review", agent_order: 2, execution_status: "running", summary: null }),
      agent({ agent_name: "data_analysis", agent_order: 3, execution_status: "waiting", summary: null }),
    ];
    render(<Pipeline agents={agents} revisionCount={2} />);
    expect(screen.getByText("Plan")).toBeInTheDocument();
    expect(screen.getByText("Literature")).toBeInTheDocument();
    expect(screen.getByText("Data")).toBeInTheDocument();
    expect(screen.getByText(/revision 2/i)).toBeInTheDocument();
  });
});

describe("MarkdownReport", () => {
  const markdown = [
    "# Research title",
    "",
    "## 1. Abstract",
    "",
    "The **workflow** retrieved records.",
    "",
    "| Variable | r |",
    "|---|---|",
    "| study_hours | 0.82 |",
    "",
    "- first finding",
    "- second finding",
  ].join("\n");

  it("renders headings, tables and lists from the stored report", () => {
    render(<MarkdownReport markdown={markdown} researchId={7} />);
    expect(screen.getByRole("heading", { name: /research title/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /1\. Abstract/i })).toBeInTheDocument();
    const table = screen.getByRole("table");
    expect(within(table).getByText("study_hours")).toBeInTheDocument();
    expect(within(table).getByText("0.82")).toBeInTheDocument();
    expect(screen.getByText("first finding")).toBeInTheDocument();
  });

  it("keeps markdown hard line breaks on separate lines", () => {
    const { container } = render(
      <MarkdownReport markdown={"**Research ID:** 3  \n**Critic decision:** approved"} researchId={7} />,
    );
    expect(container.querySelector("br")).not.toBeNull();
    expect(screen.getByText(/Research ID:/)).toBeInTheDocument();
    expect(screen.getByText(/Critic decision:/)).toBeInTheDocument();
  });

  it("renders underscore emphasis as italics instead of literal underscores", () => {
    const { container } = render(
      <MarkdownReport markdown={"_This is a transparent, rule-based rubric._"} researchId={7} />,
    );
    expect(container.querySelector("em")?.textContent).toBe("This is a transparent, rule-based rubric.");
    expect(container.textContent).not.toContain("_");
  });

  it("leaves snake_case identifiers alone when matching underscore emphasis", () => {
    const { container } = render(
      <MarkdownReport markdown={"The soil_ph and rainfall_mm variables were used."} researchId={7} />,
    );
    expect(container.querySelector("em")).toBeNull();
    expect(container.textContent).toContain("soil_ph");
    expect(container.textContent).toContain("rainfall_mm");
  });

  it("builds a table of contents from level-2 sections", () => {
    const headings = reportHeadings(markdown);
    expect(headings).toHaveLength(1);
    expect(headings[0].text).toBe("1. Abstract");
    expect(headings[0].id).toBe("1-abstract");
  });
});

describe("formatDuration", () => {
  it("formats completed executions", () => {
    const start = new Date(Date.now() - 90_000).toISOString();
    expect(formatDuration(start, new Date().toISOString())).toMatch(/1m/);
  });

  it("returns a placeholder when no start time exists", () => {
    expect(formatDuration(null)).toBe("—");
  });
});
