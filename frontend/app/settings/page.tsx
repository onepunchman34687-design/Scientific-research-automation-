"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  KeyRound,
  Loader2,
  Plug,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  buttonDanger,
  buttonPrimary,
  buttonSecondary,
  ErrorNote,
  inputClass,
  KeyValue,
  Panel,
  Spinner,
} from "@/components/ui";
import { apiDelete, apiGet, apiPost, apiPut, formatDate } from "@/lib/api";

type Provider = { id: string; label: string; base_url: string; model: string };

type ApiSettings = {
  configured: boolean;
  provider: string | null;
  base_url: string | null;
  model: string | null;
  key_hint: string | null;
  updated_at: string | null;
  server_default_configured: boolean;
  engine: { mode: string; provider: string; model: string | null; credential_source: string };
  providers: Provider[];
};

type TestResult = { ok: boolean; model: string | null; latency_ms: number | null; detail: string | null };

const ENGINE_COPY: Record<string, string> = {
  user: "Your saved API key",
  server: "Server default key",
  none: "Deterministic rules (no key)",
};

export default function SettingsPage() {
  const [settings, setSettings] = useState<ApiSettings | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [provider, setProvider] = useState("groq");
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");

  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  const applySettings = useCallback((data: ApiSettings) => {
    setSettings(data);
    setProvider(data.provider || "groq");
    setBaseUrl(data.base_url || "");
    setModel(data.model || "");
  }, []);

  const load = useCallback(async () => {
    try {
      applySettings(await apiGet<ApiSettings>("/api/settings/api"));
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Could not load settings");
    }
  }, [applySettings]);

  useEffect(() => {
    load();
  }, [load]);

  const providers = settings?.providers || [];
  const activeProvider = useMemo(
    () => providers.find((item) => item.id === provider),
    [providers, provider],
  );

  function pickProvider(id: string) {
    setProvider(id);
    setMessage(null);
    const defaults = providers.find((item) => item.id === id);
    const switchingToSaved = settings?.configured && settings.provider === id;
    setBaseUrl(switchingToSaved ? settings?.base_url || "" : defaults?.base_url || "");
    setModel(switchingToSaved ? settings?.model || "" : defaults?.model || "");
  }

  async function save() {
    setMessage(null);
    if (!apiKey.trim()) {
      setMessage({ kind: "error", text: "Paste an API key before saving." });
      return;
    }
    setSaving(true);
    try {
      const data = await apiPut<ApiSettings>("/api/settings/api", {
        provider,
        api_key: apiKey.trim(),
        base_url: baseUrl.trim() || null,
        model: model.trim() || null,
      });
      applySettings(data);
      setApiKey("");
      setMessage({
        kind: "ok",
        text: `Saved. New research runs will use ${data.model} with your key.`,
      });
    } catch (err) {
      setMessage({ kind: "error", text: err instanceof Error ? err.message : "Save failed" });
    } finally {
      setSaving(false);
    }
  }

  async function test() {
    setMessage(null);
    const draft = apiKey.trim();
    if (!draft && !settings?.configured) {
      setMessage({ kind: "error", text: "Paste an API key first, then test the connection." });
      return;
    }
    setTesting(true);
    try {
      const body = draft
        ? { provider, api_key: draft, base_url: baseUrl.trim() || null, model: model.trim() || null }
        : undefined;
      const result = await apiPost<TestResult>("/api/settings/api/test", body);
      if (result.ok) {
        setMessage({
          kind: "ok",
          text: `Connection succeeded in ${result.latency_ms} ms using ${result.model}.`,
        });
        await load();
      } else {
        setMessage({ kind: "error", text: result.detail || "The provider rejected the request." });
      }
    } catch (err) {
      setMessage({ kind: "error", text: err instanceof Error ? err.message : "Connection test failed" });
    } finally {
      setTesting(false);
    }
  }

  async function remove() {
    if (!window.confirm("Remove your saved API key? Runs will fall back to the server default or deterministic rules.")) {
      return;
    }
    setRemoving(true);
    setMessage(null);
    try {
      const data = await apiDelete<ApiSettings>("/api/settings/api");
      applySettings(data);
      setApiKey("");
      setMessage({ kind: "ok", text: "Saved key removed." });
    } catch (err) {
      setMessage({ kind: "error", text: err instanceof Error ? err.message : "Could not remove the key" });
    } finally {
      setRemoving(false);
    }
  }

  const live = settings?.engine.mode === "llm";

  return (
    <AppShell>
      <div className="animate-fade-in space-y-5">
        <header>
          <p className="text-[10px] uppercase tracking-[0.24em] text-slate-500">Settings</p>
          <h1 className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-50">API connection</h1>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-400">
            Connect an OpenAI-compatible model provider for the narrative and reasoning agents. Statistics,
            datasets and citations are always computed by deterministic code and live literature APIs, never by
            the model.
          </p>
        </header>

        {loadError && <ErrorNote message={loadError} />}
        {!settings && !loadError && <Spinner label="Loading settings" />}

        {settings && (
          <>
            <Panel
              title="Active reasoning engine"
              subtitle="Every agent output records which engine produced it, so generated wording is never mistaken for measured results."
            >
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium ring-1 ring-inset ${
                    live
                      ? "bg-mint/10 text-mint ring-mint/25"
                      : "bg-slate-500/10 text-slate-300 ring-slate-400/20"
                  }`}
                >
                  <Cpu size={12} />
                  {live ? "Live model" : "Deterministic rules"}
                </span>
                <span className="inline-flex items-center gap-1.5 rounded-full bg-white/[0.04] px-2.5 py-1 text-[11px] text-slate-300 ring-1 ring-inset ring-white/10">
                  <KeyRound size={12} />
                  {ENGINE_COPY[settings.engine.credential_source] || settings.engine.credential_source}
                </span>
              </div>
              <div className="mt-3">
                <KeyValue label="Provider" value={settings.engine.provider} />
                <KeyValue label="Model" value={settings.engine.model || "Not used (rule-based reasoning)"} />
                <KeyValue
                  label="Server default key"
                  value={settings.server_default_configured ? "Configured" : "Not configured"}
                />
                {settings.configured && (
                  <>
                    <KeyValue label="Saved key" value={settings.key_hint || "—"} />
                    <KeyValue label="Saved" value={formatDate(settings.updated_at)} />
                  </>
                )}
              </div>
            </Panel>

            <Panel
              title="Add an API key"
              subtitle="Stored encrypted for your account only. The key is never returned by the API, never written to logs and never included in reports."
            >
              <div className="space-y-4">
                <div>
                  <label className="mb-1.5 block text-[11px] uppercase tracking-wide text-slate-500">Provider</label>
                  <div className="flex flex-wrap gap-1.5">
                    {providers.map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => pickProvider(item.id)}
                        className={`rounded-lg px-3 py-2 text-xs font-medium transition ${
                          provider === item.id
                            ? "bg-white/[0.08] text-slate-100 ring-1 ring-inset ring-white/10"
                            : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-200"
                        }`}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="base-url" className="mb-1.5 block text-[11px] uppercase tracking-wide text-slate-500">
                      Base URL
                    </label>
                    <input
                      id="base-url"
                      className={inputClass}
                      value={baseUrl}
                      onChange={(event) => setBaseUrl(event.target.value)}
                      placeholder={activeProvider?.base_url || "https://api.example.com/v1"}
                      autoComplete="off"
                      spellCheck={false}
                    />
                  </div>
                  <div>
                    <label htmlFor="model" className="mb-1.5 block text-[11px] uppercase tracking-wide text-slate-500">
                      Model
                    </label>
                    <input
                      id="model"
                      className={inputClass}
                      value={model}
                      onChange={(event) => setModel(event.target.value)}
                      placeholder={activeProvider?.model || "model-id"}
                      autoComplete="off"
                      spellCheck={false}
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="api-key" className="mb-1.5 block text-[11px] uppercase tracking-wide text-slate-500">
                    API key
                  </label>
                  <input
                    id="api-key"
                    type="password"
                    className={inputClass}
                    value={apiKey}
                    onChange={(event) => setApiKey(event.target.value)}
                    placeholder={settings.configured ? "Paste a new key to replace the saved one" : "Paste your API key"}
                    autoComplete="off"
                    spellCheck={false}
                  />
                  <p className="mt-1.5 text-[11px] text-slate-500">
                    The key is sent over the connection once, encrypted at rest, and used only for your own research
                    runs.
                  </p>
                </div>

                {message && (
                  <div
                    className={`flex items-start gap-2 rounded-xl border px-3 py-2.5 text-xs ${
                      message.kind === "ok"
                        ? "border-mint/25 bg-mint/[0.06] text-mint"
                        : "border-rose-500/20 bg-rose-500/[0.06] text-rose-200"
                    }`}
                  >
                    {message.kind === "ok" ? (
                      <CheckCircle2 size={14} className="mt-0.5 shrink-0" />
                    ) : (
                      <AlertTriangle size={14} className="mt-0.5 shrink-0" />
                    )}
                    <span>{message.text}</span>
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-2">
                  <button onClick={save} disabled={saving || testing} className={buttonPrimary}>
                    {saving ? <Loader2 size={14} className="animate-spin" /> : <ShieldCheck size={14} />}
                    Save key
                  </button>
                  <button onClick={test} disabled={saving || testing} className={buttonSecondary}>
                    {testing ? <Loader2 size={14} className="animate-spin" /> : <Plug size={14} />}
                    Test connection
                  </button>
                  {settings.configured && (
                    <button onClick={remove} disabled={removing} className={buttonDanger}>
                      {removing ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
                      Remove key
                    </button>
                  )}
                </div>

              </div>
            </Panel>
          </>
        )}
      </div>
    </AppShell>
  );
}
