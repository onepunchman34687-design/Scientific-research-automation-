"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  KeyRound,
  Loader2,
  Plug,
  Power,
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

type SavedKey = {
  provider: string;
  base_url: string;
  model: string;
  key_hint: string | null;
  is_active: boolean;
  updated_at: string | null;
};

type Route = { agent: string; label: string; provider: string; provider_label: string };

type ApiSettings = {
  keys: SavedKey[];
  server_default_configured: boolean;
  engine: { mode: string; provider: string; model: string | null; credential_source: string };
  providers: Provider[];
  routing: Route[];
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
  const [busyProvider, setBusyProvider] = useState<string | null>(null);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  const providers = settings?.providers || [];
  const savedKeys = settings?.keys || [];
  const activeKey = savedKeys.find((item) => item.is_active) || null;
  const saved = useMemo(
    () => savedKeys.find((item) => item.provider === provider) || null,
    [savedKeys, provider],
  );
  const activeProvider = useMemo(
    () => providers.find((item) => item.id === provider),
    [providers, provider],
  );

  const applySettings = useCallback((data: ApiSettings, nextProvider?: string) => {
    setSettings(data);
    const target = nextProvider || data.keys.find((item) => item.is_active)?.provider || data.providers[0]?.id || "groq";
    const preset = data.providers.find((item) => item.id === target);
    const stored = data.keys.find((item) => item.provider === target);
    setProvider(target);
    setBaseUrl(stored?.base_url || preset?.base_url || "");
    setModel(stored?.model || preset?.model || "");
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

  function pickProvider(id: string) {
    const preset = providers.find((item) => item.id === id);
    const stored = savedKeys.find((item) => item.provider === id);
    setProvider(id);
    setBaseUrl(stored?.base_url || preset?.base_url || "");
    setModel(stored?.model || preset?.model || "");
    setApiKey("");
    setMessage(null);
  }

  async function save() {
    setMessage(null);
    if (!apiKey.trim()) {
      setMessage({
        kind: "error",
        text: saved ? "Paste a new key to replace this provider's saved key." : "Paste an API key before saving.",
      });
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
      applySettings(data, provider);
      setApiKey("");
      const label = providers.find((item) => item.id === provider)?.label || provider;
      setMessage({
        kind: "ok",
        text: `Saved. ${label} is the active provider, so new runs use ${model.trim() || activeProvider?.model}.`,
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
    if (!draft && !activeKey) {
      setMessage({ kind: "error", text: "Paste an API key first, then test the connection." });
      return;
    }
    if (!draft && !saved) {
      setMessage({
        kind: "error",
        text: "Save a key for this provider, or paste one to test the draft connection.",
      });
      return;
    }
    if (!draft && saved && !saved.is_active) {
      setMessage({
        kind: "error",
        text: `This key is not active yet. Activate ${activeProvider?.label || provider} or paste a key to test it directly.`,
      });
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
      } else {
        setMessage({ kind: "error", text: result.detail || "The provider rejected the request." });
      }
    } catch (err) {
      setMessage({ kind: "error", text: err instanceof Error ? err.message : "Connection test failed" });
    } finally {
      setTesting(false);
    }
  }

  async function activate(target: string) {
    setMessage(null);
    setBusyProvider(target);
    try {
      const data = await apiPost<ApiSettings>(`/api/settings/api/${target}/activate`);
      applySettings(data, target);
      const label = providers.find((item) => item.id === target)?.label || target;
      setMessage({ kind: "ok", text: `${label} is now the active provider.` });
    } catch (err) {
      setMessage({ kind: "error", text: err instanceof Error ? err.message : "Could not activate the key" });
    } finally {
      setBusyProvider(null);
    }
  }

  async function remove(target: string) {
    const label = providers.find((item) => item.id === target)?.label || target;
    if (!window.confirm(`Remove the saved ${label} key? Runs fall back to another saved key or deterministic rules.`)) {
      return;
    }
    setMessage(null);
    setBusyProvider(target);
    try {
      const data = await apiDelete<ApiSettings>(`/api/settings/api/${target}`);
      applySettings(data, data.keys.some((item) => item.provider === target) ? target : undefined);
      setMessage({ kind: "ok", text: `${label} key removed.` });
    } catch (err) {
      setMessage({ kind: "error", text: err instanceof Error ? err.message : "Could not remove the key" });
    } finally {
      setBusyProvider(null);
    }
  }

  const live = settings?.engine.mode === "llm";

  return (
    <AppShell>
      <div className="animate-fade-in space-y-5">
        <header>
          <p className="text-[10px] uppercase tracking-[0.24em] text-slate-500">Settings</p>
          <h1 className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-50">API connections</h1>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-400">
            Save a key for any of the OpenAI-compatible providers below and choose which one your runs use.
            Statistics, datasets and citations are always computed by deterministic code and live literature APIs,
            never by the model.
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
                <KeyValue
                  label="Provider"
                  value={
                    providers.find((item) => item.id === settings.engine.provider)?.label ||
                    settings.engine.provider
                  }
                />
                <KeyValue label="Model" value={settings.engine.model || "Not used (rule-based reasoning)"} />
                <KeyValue
                  label="Server default key"
                  value={settings.server_default_configured ? "Configured" : "Not configured"}
                />
                <KeyValue label="Saved keys" value={savedKeys.length ? `${savedKeys.length} of 7 providers` : "None"} />
              </div>
            </Panel>

            <Panel
              title="Providers"
              subtitle="Pick a provider, paste its key once. Saved keys stay encrypted for your account and only the active one is used for new runs."
            >
              <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
                {providers.map((item) => {
                  const stored = savedKeys.find((key) => key.provider === item.id);
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => pickProvider(item.id)}
                      className={`flex items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-xs font-medium transition ${
                        provider === item.id
                          ? "bg-white/[0.08] text-slate-100 ring-1 ring-inset ring-white/10"
                          : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-200"
                      }`}
                    >
                      <span className="truncate">{item.label}</span>
                      {stored && (
                        <span
                          className={`shrink-0 rounded-full px-1.5 py-0.5 text-[9px] uppercase tracking-wide ring-1 ring-inset ${
                            stored.is_active
                              ? "bg-mint/10 text-mint ring-mint/25"
                              : "bg-white/[0.04] text-slate-400 ring-white/10"
                          }`}
                        >
                          {stored.is_active ? "active" : "saved"}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </Panel>

            <Panel
              title="Agent routing"
              subtitle="Each agent asks its own provider first. If that provider rate-limits, errors or is not configured, the run falls over to the next saved provider instead of failing."
            >
              <ul className="divide-y divide-white/[0.05]">
                {settings.routing.map((route) => {
                  const wired = savedKeys.some((key) => key.provider === route.provider);
                  return (
                    <li key={route.agent} className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <span className="text-xs text-slate-300">{route.label}</span>
                      <span className="flex items-center gap-2 text-[11px] text-slate-400">
                        {route.provider_label}
                        <span
                          className={`rounded-full px-1.5 py-0.5 text-[9px] uppercase tracking-wide ring-1 ring-inset ${
                            wired
                              ? "bg-mint/10 text-mint ring-mint/25"
                              : "bg-white/[0.04] text-slate-500 ring-white/10"
                          }`}
                        >
                          {wired ? "key saved" : "not set"}
                        </span>
                      </span>
                    </li>
                  );
                })}
              </ul>
              <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
                Keys are read from your saved providers and the server environment; nothing is hardcoded. A provider
                without a key is skipped, so one saved key still lets every agent run.
              </p>
            </Panel>

            <Panel
              title={saved ? `${activeProvider?.label || provider} key` : `Add a ${activeProvider?.label || provider} key`}
              subtitle={
                saved
                  ? `Saved as ${saved.key_hint || "a hidden key"}. Saving a new key replaces it.`
                  : "Stored encrypted for your account only. Never returned by the API, logged, or written into reports."
              }
            >
              <div className="space-y-4">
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
                    placeholder={saved ? "Paste a new key to replace the saved one" : "Paste your API key"}
                    autoComplete="off"
                    spellCheck={false}
                  />
                  <p className="mt-1.5 text-[11px] text-slate-500">
                    Sent once over the connection, encrypted at rest, and used only for your own research runs.
                  </p>
                </div>

                {provider === "cloudflare" && (
                  <p className="rounded-xl border border-white/[0.07] bg-ink-900/50 px-3 py-2 text-[11px] leading-relaxed text-slate-400">
                    Cloudflare needs your account ID in the base URL: replace <span className="text-slate-200">YOUR_ACCOUNT_ID</span> with
                    it. Use an API token with the Workers AI permission.
                  </p>
                )}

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
                    {saved ? "Replace key" : "Save key"}
                  </button>
                  <button onClick={test} disabled={saving || testing} className={buttonSecondary}>
                    {testing ? <Loader2 size={14} className="animate-spin" /> : <Plug size={14} />}
                    Test connection
                  </button>
                  {saved && !saved.is_active && (
                    <button
                      onClick={() => activate(provider)}
                      disabled={busyProvider === provider}
                      className={buttonSecondary}
                    >
                      {busyProvider === provider ? <Loader2 size={14} className="animate-spin" /> : <Power size={14} />}
                      Use this provider
                    </button>
                  )}
                  {saved && (
                    <button
                      onClick={() => remove(provider)}
                      disabled={busyProvider === provider}
                      className={buttonDanger}
                    >
                      {busyProvider === provider ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
                      Remove key
                    </button>
                  )}
                </div>
              </div>
            </Panel>

            {savedKeys.length > 0 && (
              <Panel title="Saved keys" subtitle="Only the active provider is used for new runs.">
                <ul className="divide-y divide-white/[0.05]">
                  {savedKeys.map((item) => {
                    const label = providers.find((entry) => entry.id === item.provider)?.label || item.provider;
                    return (
                      <li key={item.provider} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                        <div className="min-w-0">
                          <p className="flex items-center gap-2 text-xs font-medium text-slate-200">
                            {label}
                            {item.is_active && (
                              <span className="rounded-full bg-mint/10 px-1.5 py-0.5 text-[9px] uppercase tracking-wide text-mint ring-1 ring-inset ring-mint/25">
                                active
                              </span>
                            )}
                          </p>
                          <p className="mt-0.5 truncate text-[11px] text-slate-500">
                            {item.key_hint || "hidden key"} · {item.model} · saved {formatDate(item.updated_at)}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          {!item.is_active && (
                            <button
                              onClick={() => activate(item.provider)}
                              disabled={busyProvider === item.provider}
                              className="inline-flex items-center gap-1 text-[11px] text-slate-400 transition hover:text-slate-100"
                            >
                              <Power size={12} /> Use
                            </button>
                          )}
                          <button
                            onClick={() => remove(item.provider)}
                            disabled={busyProvider === item.provider}
                            className="inline-flex items-center gap-1 text-[11px] text-slate-500 transition hover:text-rose-300"
                          >
                            <Trash2 size={12} /> Remove
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
                <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
                  Need an OpenAI-compatible endpoint that is not listed? Pick <span className="text-slate-300">Custom
                  endpoint</span> and give its base URL and model.
                </p>
              </Panel>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
