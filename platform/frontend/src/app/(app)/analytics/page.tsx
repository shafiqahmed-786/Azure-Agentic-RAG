"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { StatCard } from "@/components/StatCard";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { formatMs } from "@/lib/utils";
import type { AnalyticsOverview, AnalyticsTimeseriesItem, Workspace } from "@/lib/types";
import { Activity, AlertTriangle, Clock, FileText, MessagesSquare } from "lucide-react";

export default function AnalyticsPage() {
  const workspaces = useQuery({
    queryFn: () => api<Workspace[]>("/api/v1/workspaces"),
    queryKey: ["workspaces"],
  });
  const effectiveWorkspaceId = workspaces.data?.[0]?.id || "";
  const analytics = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () => api<AnalyticsOverview>(`/api/v1/workspaces/${effectiveWorkspaceId}/analytics/overview`),
    queryKey: ["analytics", "overview", effectiveWorkspaceId],
  });
  // Backend timeseries: [{day, runs, avg_latency_ms}] — overview has no series.
  const timeseries = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () =>
      api<AnalyticsTimeseriesItem[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/analytics/timeseries`),
    queryKey: ["analytics", "timeseries", effectiveWorkspaceId],
  });

  if (analytics.isLoading || workspaces.isLoading) return <LoadingSkeleton rows={4} />;

  if (!effectiveWorkspaceId) {
    return (
      <EmptyState
        title="Select a workspace"
        description="Create a workspace first — analytics are scoped to a workspace."
      />
    );
  }

  if (analytics.isError) {
    return (
      <EmptyState
        title="Could not load analytics"
        description={analytics.error instanceof Error ? analytics.error.message : "The analytics service did not respond."}
        action={
          <Button onClick={() => void analytics.refetch()} variant="outline">
            Retry
          </Button>
        }
      />
    );
  }

  const a = analytics.data;
  const series = timeseries.data ?? [];
  const volume = series.map((s) => ({ count: s.runs, date: s.day }));
  const latency = series.map((s) => ({ avg_latency_ms: s.avg_latency_ms, date: s.day }));
  const ingestion = a?.ingestion;
  const ingestionTotal = ingestion?.total ?? (ingestion?.completed ?? 0) + (ingestion?.failed ?? 0);
  const hasAnyData =
    (a?.counts.messages ?? 0) > 0 || volume.length > 0 || latency.length > 0 || ingestionTotal > 0;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard icon={MessagesSquare} label="Total queries" value={String(a?.counts.messages ?? 0)} />
        <StatCard icon={Clock} label="Avg latency" value={formatMs(a?.avg_latency_ms)} />
        <StatCard icon={FileText} label="Documents indexed" value={String(a?.counts.documents ?? 0)} />
        <StatCard
          icon={AlertTriangle}
          label="Error rate"
          value={a?.error_rate !== undefined && a?.error_rate !== null ? `${(a.error_rate * 100).toFixed(1)}%` : "—"}
        />
      </div>

      {!hasAnyData && (
        <EmptyState
          title="No analytics data yet"
          description="Charts will populate once queries, documents and ingestion jobs exist. Send a chat message or upload a document to get started."
        />
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <ChartCard title="Query volume" empty={volume.length === 0}>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={volume}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" />
              <YAxis allowDecimals={false} />
              <Tooltip />
              <Bar dataKey="count" fill="hsl(var(--primary))" />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="Latency (avg ms)" empty={latency.length === 0}>
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={latency}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" />
              <YAxis />
              <Tooltip />
              <Line type="monotone" dataKey="avg_latency_ms" stroke="hsl(var(--primary))" strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Token usage</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-semibold">{(a?.total_tokens ?? 0).toLocaleString()}</p>
            <p className="text-sm text-muted-foreground">
              Total tokens across agent runs in this workspace. The backend reports a workspace total only, not a per-day series.
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Ingestion</CardTitle>
          </CardHeader>
          <CardContent>
            {ingestionTotal === 0 ? (
              <p className="text-sm text-muted-foreground">No ingestion jobs recorded yet.</p>
            ) : (
              <div className="space-y-2 text-sm">
                <p>
                  <span className="font-medium text-emerald-600">{ingestion?.completed ?? 0} succeeded</span>
                  {" · "}
                  <span className="font-medium text-destructive">{ingestion?.failed ?? 0} failed</span>
                  {" · "}
                  {ingestionTotal} total
                </p>
                <div className="h-3 w-full overflow-hidden rounded-full bg-muted" role="img" aria-label={`Ingestion success ${ingestionTotal ? Math.round(((ingestion?.completed ?? 0) / ingestionTotal) * 100) : 0}%`}>
                  <div
                    className="h-full bg-emerald-600"
                    style={{ width: `${ingestionTotal ? ((ingestion?.completed ?? 0) / ingestionTotal) * 100 : 0}%` }}
                  />
                </div>
                <p className="flex items-center gap-1 text-xs text-muted-foreground">
                  <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                  Ingestion success rate:{" "}
                  {ingestionTotal ? (((ingestion?.completed ?? 0) / ingestionTotal) * 100).toFixed(1) : "0"}%
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function ChartCard({
  children,
  empty,
  title,
}: {
  children: React.ReactNode;
  empty: boolean;
  title: string;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        {empty ? <p className="py-8 text-center text-sm text-muted-foreground">No data for this chart yet.</p> : children}
      </CardContent>
    </Card>
  );
}
