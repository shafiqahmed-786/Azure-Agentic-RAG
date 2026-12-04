"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { DataTable } from "@/components/DataTable";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { formatMs } from "@/lib/utils";
import type { AgentRun, Workspace } from "@/lib/types";

export default function AgentsPage() {
  const [workspaceId, setWorkspaceId] = useState("");
  const [traceFilter, setTraceFilter] = useState("");
  const [appliedTrace, setAppliedTrace] = useState("");

  const workspaces = useQuery({
    queryFn: () => api<Workspace[]>("/api/v1/workspaces"),
    queryKey: ["workspaces"],
  });
  const effectiveWorkspaceId = workspaceId || workspaces.data?.[0]?.id || "";
  const runs = useQuery({
    enabled: effectiveWorkspaceId !== "",
    // Backend has no ?trace_id list filter: trace lookup is GET .../agent-runs/trace/{trace_id}.
    queryFn: () =>
      api<AgentRun[]>(
        appliedTrace
          ? `/api/v1/workspaces/${effectiveWorkspaceId}/agent-runs/trace/${encodeURIComponent(appliedTrace)}`
          : `/api/v1/workspaces/${effectiveWorkspaceId}/agent-runs`,
      ),
    queryKey: ["agent-runs", effectiveWorkspaceId, appliedTrace],
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="flex-1 space-y-1.5">
          <label htmlFor="agents-ws" className="text-sm font-medium">
            Workspace
          </label>
          <select
            id="agents-ws"
            value={workspaceId}
            onChange={(e) => setWorkspaceId(e.target.value)}
            className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value="">Select a workspace</option>
            {workspaces.data?.map((w) => (
              <option key={w.id} value={w.id}>
                {w.name}
              </option>
            ))}
          </select>
        </div>
      </div>
      {!effectiveWorkspaceId && !workspaces.isLoading && (
        <p className="text-sm text-muted-foreground">Select a workspace to list its agent runs.</p>
      )}
      <form
        className="flex flex-col gap-2 sm:flex-row sm:items-end"
        onSubmit={(e) => {
          e.preventDefault();
          setAppliedTrace(traceFilter.trim());
        }}
      >
        <div className="flex-1 space-y-1.5">
          <label htmlFor="trace-filter" className="text-sm font-medium">
            Filter by trace ID
          </label>
          <Input
            id="trace-filter"
            placeholder="Paste a trace ID from a chat answer…"
            value={traceFilter}
            onChange={(e) => setTraceFilter(e.target.value)}
          />
        </div>
        <Button type="submit">Filter</Button>
        {appliedTrace && (
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setTraceFilter("");
              setAppliedTrace("");
            }}
          >
            Clear
          </Button>
        )}
      </form>

      {runs.isLoading ? (
        <LoadingSkeleton rows={5} />
      ) : runs.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {runs.error instanceof Error ? runs.error.message : "Could not load agent runs."}
        </p>
      ) : runs.data && runs.data.length > 0 ? (
        <DataTable
          columns={[
            { key: "agent", label: "Agent" },
            { key: "status", label: "Status" },
            { key: "latency", label: "Latency" },
            { key: "trace", label: "Trace ID" },
            { key: "output", label: "Output" },
          ]}
          rows={runs.data.map((r) => ({
            agent: <span className="font-medium">{r.agent_name}</span>,
            latency: formatMs(r.latency_ms),
            output: <span className="line-clamp-2 max-w-md">{r.output_text ?? "—"}</span>,
            status: (
              <Badge
                variant={
                  r.status.toLowerCase() === "failed" || r.status.toLowerCase() === "error"
                    ? "destructive"
                    : r.status.toLowerCase() === "completed" || r.status.toLowerCase() === "success"
                      ? "success"
                      : "secondary"
                }
              >
                {r.status}
              </Badge>
            ),
            trace: <code className="break-all font-mono text-xs">{r.trace_id}</code>,
          }))}
        />
      ) : (
        <EmptyState
          title="No agent runs yet"
          description="Agent runs appear here after a chat. Paste a trace ID above to filter to one conversation's runs."
        />
      )}
    </div>
  );
}
