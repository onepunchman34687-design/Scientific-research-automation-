"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Cpu } from "lucide-react";
import { apiGet } from "@/lib/api";

type Engine = {
  mode: string;
  provider: string;
  model: string | null;
  credential_source: string;
};

const SOURCE_LABEL: Record<string, string> = {
  user: "your key",
  server: "server key",
  none: "no key",
};

/**
 * Shows which reasoning engine the next run will use: a live model or the
 * labelled deterministic-rules fallback. Links to Settings to change it.
 */
export function EngineBadge({ className = "" }: { className?: string }) {
  const [engine, setEngine] = useState<Engine | null>(null);

  useEffect(() => {
    apiGet<{ engine: Engine }>("/api/settings/api")
      .then((data) => setEngine(data.engine))
      .catch(() => setEngine(null));
  }, []);

  if (!engine) return null;
  const live = engine.mode === "llm";

  return (
    <Link
      href="/settings"
      title={
        live
          ? `Agents write with ${engine.model} via ${engine.provider} (${SOURCE_LABEL[engine.credential_source] || engine.credential_source}). Statistics and citations stay deterministic.`
          : "No API key configured, so agents use transparent rule-based reasoning. Statistics and citations are always deterministic."
      }
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium ring-1 ring-inset transition hover:opacity-90 ${
        live
          ? "bg-mint/10 text-mint ring-mint/25"
          : "bg-slate-500/10 text-slate-300 ring-slate-400/20"
      } ${className}`}
    >
      <Cpu size={12} />
      {live ? `Live model · ${engine.model}` : "Deterministic rules"}
      <span className="opacity-70">· {SOURCE_LABEL[engine.credential_source] || engine.credential_source}</span>
    </Link>
  );
}
