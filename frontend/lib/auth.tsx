"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { apiGet, apiPost, getToken, setToken } from "./api";
import type { User } from "./types";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const localLogin = useCallback(async () => {
    const response = await apiPost<TokenResponse>("/api/auth/local");
    setToken(response.access_token);
    setUser(response.user);
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function boot() {
      try {
        if (getToken()) {
          const me = await apiGet<User>("/api/auth/me");
          if (!cancelled) setUser(me);
        } else {
          await localLogin();
        }
      } catch {
        setToken(null);
        try {
          await localLogin();
        } catch {
          if (!cancelled) setUser(null);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    boot();
    const handleUnauthorized = () => {
      setToken(null);
      setUser(null);
      void localLogin().catch(() => {});
    };
    window.addEventListener("aperture:unauthorized", handleUnauthorized);
    return () => {
      cancelled = true;
      window.removeEventListener("aperture:unauthorized", handleUnauthorized);
    };
  }, [localLogin]);

  const value = useMemo(() => ({ user, loading }), [user, loading]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
