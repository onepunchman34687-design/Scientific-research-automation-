"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, FlaskConical, Loader2 } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { buttonPrimary, ErrorNote, inputClass } from "@/components/ui";

export default function RegisterPage() {
  const { register, user, loading } = useAuth();
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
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
      await register(username.trim(), email.trim(), password);
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="relative flex min-h-screen items-center justify-center px-4 py-10">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,rgba(109,139,255,0.16),transparent_55%),radial-gradient(ellipse_at_bottom_right,rgba(57,217,184,0.10),transparent_50%)]" />
      <div className="relative w-full max-w-md rounded-3xl border border-white/[0.07] bg-ink-900/80 p-8 shadow-panel backdrop-blur">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-accent to-mint text-ink-950">
            <FlaskConical size={20} strokeWidth={2.4} />
          </span>
          <div>
            <p className="text-sm font-semibold text-slate-100">Aperture</p>
            <p className="text-[10px] uppercase tracking-[0.22em] text-slate-500">Research OS</p>
          </div>
        </div>

        <h1 className="mt-6 text-xl font-semibold text-slate-100">Create your researcher account</h1>
        <p className="mt-1 text-xs text-slate-400">Your projects, datasets and reports stay scoped to your account.</p>

        <form onSubmit={submit} className="mt-6 space-y-4">
          <div>
            <label className="mb-1.5 block text-[11px] font-medium uppercase tracking-wide text-slate-500">Username</label>
            <input
              className={inputClass}
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              minLength={3}
              pattern="[A-Za-z0-9_.\-]+"
              autoComplete="username"
              required
            />
          </div>
          <div>
            <label className="mb-1.5 block text-[11px] font-medium uppercase tracking-wide text-slate-500">Email</label>
            <input
              className={inputClass}
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              autoComplete="email"
              required
            />
          </div>
          <div>
            <label className="mb-1.5 block text-[11px] font-medium uppercase tracking-wide text-slate-500">
              Password (min. 8 characters)
            </label>
            <input
              className={inputClass}
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              minLength={8}
              autoComplete="new-password"
              required
            />
          </div>
          {error && <ErrorNote message={error} />}
          <button type="submit" disabled={busy} className={`${buttonPrimary} w-full`}>
            {busy ? <Loader2 size={16} className="animate-spin" /> : <ArrowRight size={16} />}
            {busy ? "Creating account" : "Create account"}
          </button>
        </form>

        <p className="mt-5 text-xs text-slate-500">
          Already registered?{" "}
          <Link href="/login" className="text-accent-soft hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </main>
  );
}
