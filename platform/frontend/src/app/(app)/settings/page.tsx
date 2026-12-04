"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, XCircle } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { API_URL, api } from "@/lib/api";
import { formatDate } from "@/lib/utils";
import type { HealthStatus, ProvidersResponse } from "@/lib/types";

export default function SettingsPage() {
  // Backend GET /providers returns {active_provider, providers: [{provider, configured, detail}]}.
  const providers = useQuery({
    queryFn: () => api<ProvidersResponse>("/api/v1/providers"),
    queryKey: ["providers"],
  });
  const health = useQuery({
    queryFn: () => api<HealthStatus>("/health"),
    queryKey: ["health"],
  });

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Backend health</CardTitle>
          <CardDescription>Live status of the API this frontend talks to.</CardDescription>
        </CardHeader>
        <CardContent>
          {health.isLoading ? (
            <LoadingSkeleton rows={1} />
          ) : health.isError ? (
            <p role="alert" className="text-sm text-destructive">
              Health check failed: {health.error instanceof Error ? health.error.message : "unknown error"}. Is the
              backend running at {API_URL}?
            </p>
          ) : (
            <dl className="grid gap-2 text-sm sm:grid-cols-3">
              <div>
                <dt className="text-muted-foreground">Status</dt>
                <dd className="font-medium">{health.data?.status ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Provider</dt>
                <dd className="font-medium">{health.data?.provider ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Database</dt>
                <dd className="font-medium">{health.data?.database ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Redis</dt>
                <dd className="font-medium">{health.data?.redis ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">API base URL</dt>
                <dd className="break-all font-mono text-xs">{API_URL}</dd>
              </div>
            </dl>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Providers</CardTitle>
          <CardDescription>
            LLM and embedding providers are configured server-side via environment variables. These settings are
            read-only here — change them in the backend deployment, not in this UI.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {providers.isLoading ? (
            <LoadingSkeleton rows={3} />
          ) : providers.isError ? (
            <EmptyState
              title="Could not load providers"
              description={providers.error instanceof Error ? providers.error.message : "The providers endpoint did not respond."}
              action={
                <Button onClick={() => void providers.refetch()} variant="outline">
                  Retry
                </Button>
              }
            />
          ) : providers.data && providers.data.providers.length > 0 ? (
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">
                Active provider: <span className="font-medium text-foreground">{providers.data.active_provider}</span>
              </p>
              <ul className="space-y-2">
                {providers.data.providers.map((p) => (
                  <li key={p.provider} className="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
                    <span>
                      <span className="font-medium">{p.provider}</span>
                      {p.detail && <span className="text-muted-foreground"> · {p.detail}</span>}
                    </span>
                    <span className="flex items-center gap-2">
                      {p.configured ? (
                        <Badge variant="success">
                          <CheckCircle2 className="mr-1 h-3 w-3" aria-hidden="true" />
                          Configured
                        </Badge>
                      ) : (
                        <Badge variant="warning">
                          <XCircle className="mr-1 h-3 w-3" aria-hidden="true" />
                          Not configured
                        </Badge>
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <EmptyState title="No providers reported" description="The backend returned an empty provider list." />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Configuration</CardTitle>
          <CardDescription>How this frontend is configured.</CardDescription>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-2 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-muted-foreground">API base URL (NEXT_PUBLIC_API_URL)</dt>
              <dd className="break-all font-mono text-xs">{API_URL}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Auth storage</dt>
              <dd>
                Access token in <code className="rounded bg-muted px-1 text-xs">localStorage[&quot;ars_token&quot;]</code>,
                refresh token in <code className="rounded bg-muted px-1 text-xs">localStorage[&quot;ars_refresh&quot;]</code>
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Theme</dt>
              <dd>
                Light/dark preference in <code className="rounded bg-muted px-1 text-xs">localStorage[&quot;ars_theme&quot;]</code>
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Checked</dt>
              <dd>{formatDate(new Date().toISOString())}</dd>
            </div>
          </dl>
        </CardContent>
      </Card>
    </div>
  );
}
