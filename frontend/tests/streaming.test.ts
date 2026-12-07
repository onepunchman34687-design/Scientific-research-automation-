import { afterEach, describe, expect, it, vi } from "vitest";
import { streamProgress } from "@/lib/api";
import type { StatusPayload } from "@/lib/types";

function sseResponse(frames: string[]): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const frame of frames) controller.enqueue(encoder.encode(frame));
      controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

const snapshot = {
  status: "running",
  agents: [{ id: 1, agent_name: "research_lead", execution_status: "completed" }],
  logs: [],
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("streamProgress", () => {
  it("delivers progress snapshots", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => sseResponse([`event: progress\ndata: ${JSON.stringify(snapshot)}\n\n`])));
    const seen: StatusPayload[] = [];
    await streamProgress(1, (payload) => seen.push(payload));
    expect(seen).toHaveLength(1);
    expect(seen[0].agents).toHaveLength(1);
  });

  it("ignores done frames that carry only a status marker", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        sseResponse([
          `event: progress\ndata: ${JSON.stringify(snapshot)}\n\n`,
          `event: done\ndata: ${JSON.stringify({ status: "completed" })}\n\n`,
        ]),
      ),
    );
    const seen: StatusPayload[] = [];
    await streamProgress(1, (payload) => seen.push(payload));
    // A done frame has no agent list and must never reach the page, otherwise
    // the workspace crashes on `agents.find(...)`.
    expect(seen).toHaveLength(1);
    expect(Array.isArray(seen[0].agents)).toBe(true);
  });
});
