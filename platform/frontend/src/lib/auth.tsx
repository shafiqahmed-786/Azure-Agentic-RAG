"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { api, clearTokens, getToken, setTokens } from "./api";
import type { AuthTokens, User } from "./types";

interface AuthContextValue {
  user: User | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [hasToken, setHasToken] = useState<boolean>(() => getToken() !== null);

  const meQuery = useQuery({
    enabled: hasToken,
    queryFn: () => api<User>("/api/v1/auth/me"),
    queryKey: ["me"],
    retry: false,
  });

  useEffect(() => {
    if (meQuery.isError) {
      clearTokens();
      setHasToken(false);
    }
  }, [meQuery.isError]);

  const loginMutation = useMutation({
    mutationFn: async ({ email, password }: { email: string; password: string }) =>
      api<AuthTokens>("/api/v1/auth/login", {
        body: { email, password },
        method: "POST",
        skipAuth: true,
      }),
    onSuccess: (tokens) => {
      setTokens(tokens.access_token, tokens.refresh_token);
      setHasToken(true);
      void queryClient.invalidateQueries({ queryKey: ["me"] });
      router.push("/dashboard");
    },
  });

  const registerMutation = useMutation({
    mutationFn: async ({
      email,
      fullName,
      password,
    }: {
      email: string;
      fullName: string;
      password: string;
    }) =>
      api<AuthTokens>("/api/v1/auth/register", {
        body: { email, full_name: fullName, password },
        method: "POST",
        skipAuth: true,
      }),
    onSuccess: (tokens) => {
      setTokens(tokens.access_token, tokens.refresh_token);
      setHasToken(true);
      void queryClient.invalidateQueries({ queryKey: ["me"] });
      router.push("/dashboard");
    },
  });

  const logout = useCallback(async () => {
    try {
      await api("/api/v1/auth/logout", { method: "POST" });
    } catch {
      // Logout is best-effort; always clear local tokens.
    }
    clearTokens();
    setHasToken(false);
    queryClient.clear();
    router.push("/login");
  }, [queryClient, router]);

  const value = useMemo<AuthContextValue>(
    () => ({
      isAuthenticated: hasToken && meQuery.data !== undefined,
      isLoading: meQuery.isLoading || loginMutation.isPending || registerMutation.isPending,
      login: async (email: string, password: string) => {
        await loginMutation.mutateAsync({ email, password });
      },
      logout,
      register: async (email: string, password: string, fullName: string) => {
        await registerMutation.mutateAsync({ email, fullName, password });
      },
      user: meQuery.data ?? null,
    }),
    [hasToken, loginMutation, logout, meQuery.data, meQuery.isLoading, registerMutation],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !isAuthenticated) router.replace("/login");
  }, [isAuthenticated, isLoading, router]);

  if (isLoading || !isAuthenticated) {
    return (
      <div className="flex min-h-screen items-center justify-center" role="status" aria-label="Loading">
        <p className="text-sm text-muted-foreground">Loading…</p>
      </div>
    );
  }
  return <>{children}</>;
}
