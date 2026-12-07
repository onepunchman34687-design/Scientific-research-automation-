"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, FlaskConical, Loader2 } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { buttonPrimary, ErrorNote, inputClass } from "@/components/ui";

export default function LoginPage() {
  const { login, user, loading } = useAuth();
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!loading && user) router.replace("/");
  }, [loading, user, router]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="relative flex min-h-screen items-center justify-center px-4 py-10">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,rgba(109,139,255,0.16),transparent_55%),radial-gradient(ellipse_at_bottom_right,rgba(57,217,184,0.10),transparent_50%)]" />
      <div className="relative grid w-full max-w-4xl overflow-hidden rounded-3xl border border-white/[0.07] bg-ink-900/80 shadow-panel backdrop-blur md:grid-cols-2">
        <div className="hidden flex-col justify-between border-r border-white/[0.06] bg-gradient-to-br from-ink-800/80 to-ink-950/80 p-8 md:flex">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-accent to-mint text-ink-950">
              <FlaskConical size={20} strokeWidth={2.4} />
            </span>
            <div>
              <p className="text-sm font-semibold text-slate-100">Aperture</p>
              <p className="text-[10px] uppercase tracking-[0.22em] text-slate-500">Research OS</p>
            </div>
          </div>
          <div className="space-y-4">
            <h1 className="text-2xl font-semibold leading-snug text-slate-100">
              Seven specialised agents. One auditable research record.
            </h1>
            <ul className="space-y-2 text-xs leading-relaxed text-slate-400">
              <li>• Live literature from OpenAlex, Semantic Scholar and Crossref</li>
              <li>• Assumption-aware statistics with SciPy and Statsmodels</li>
              <li>• Independent critic review with revision limits</li>
              <li>• PDF and Markdown reports with full evidence traceability</li>
            </ul>
          </div>
          <p className="text-[10px] leading-relaxed text-slate-600">
            Correlation is never reported as causation. Hypotheses are generated proposals, not verified facts.
          </p>
        </div>

        <div className="p-8">
          <p className="text-[10px] uppercase tracking-[0.2em] text-slate-500">Researcher access</p>
          <h2 className="mt-2 text-xl font-semibold text-slate-100">Sign in</h2>
          <p className="mt-1 text-xs text-slate-400">Continue to your research workspace.</p>

          <form onSubmit={submit} className="mt-6 space-y-4">
            <div>
              <label className="mb-1.5 block text-[11px] font-medium uppercase tracking-wide text-slate-500">
                Username or email
              </label>
              <input
                className={inputClass}
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                autoComplete="username"
                required
              />
            </div>
            <div>
              <label className="mb-1.5 block text-[11px] font-medium uppercase tracking-wide text-slate-500">
                Password
              </label>
              <input
                className={inputClass}
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
                required
              />
            </div>
            {error && <ErrorNote message={error} />}
            <button type="submit" disabled={busy} className={`${buttonPrimary} w-full`}>
              {busy ? <Loader2 size={16} className="animate-spin" /> : <ArrowRight size={16} />}
              {busy ? "Signing in" : "Sign in"}
            </button>
          </form>

          <p className="mt-5 text-xs text-slate-500">
            No account?{" "}
            <Link href="/register" className="text-accent-soft hover:underline">
              Create one
            </Link>
          </p>
        </div>
      </div>
    </main>
  );
}
