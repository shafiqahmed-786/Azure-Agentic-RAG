"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { DataTable } from "@/components/DataTable";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ApiRequestError, api } from "@/lib/api";
import type { KnowledgeBase, RetrievalCompareResult, RetrievalResponse, RetrievalResult, Workspace } from "@/lib/types";

const searchSchema = z.object({
  mode: z.enum(["dense", "bm25", "hybrid"]),
  query: z.string().min(1, "Enter a query."),
  threshold: z.coerce.number().min(0).max(1),
  top_k: z.coerce.number().int().min(1).max(50),
});

type SearchValues = z.infer<typeof searchSchema>;

const MODES = ["dense", "bm25", "hybrid"] as const;

export default function PlaygroundPage() {
  const [workspaceId, setWorkspaceId] = useState("");
  const [kbId, setKbId] = useState("");
  const [results, setResults] = useState<RetrievalResult[] | null>(null);
  const [compare, setCompare] = useState<RetrievalCompareResult[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const workspaces = useQuery({
    queryFn: () => api<Workspace[]>("/api/v1/workspaces"),
    queryKey: ["workspaces"],
  });
  const effectiveWorkspaceId = workspaceId || workspaces.data?.[0]?.id || "";
  const knowledgeBases = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () => api<KnowledgeBase[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/knowledge-bases`),
    queryKey: ["knowledge-bases", effectiveWorkspaceId],
  });

  const form = useForm<SearchValues>({
    defaultValues: { mode: "hybrid", query: "", threshold: 0, top_k: 5 },
    resolver: zodResolver(searchSchema),
  });

  const searchMutation = useMutation({
    // Backend returns RetrievalResponse {chunks, mode, latency_ms}, not a bare array.
    mutationFn: (values: SearchValues) =>
      api<RetrievalResponse>(`/api/v1/workspaces/${effectiveWorkspaceId}/retrieval/search`, {
        body: {
          knowledge_base_id: kbId || undefined,
          mode: values.mode,
          query: values.query,
          threshold: values.threshold > 0 ? values.threshold : undefined,
          top_k: values.top_k,
          workspace_id: effectiveWorkspaceId,
        },
        method: "POST",
      }),
    onError: (err) => setError(err instanceof ApiRequestError ? err.message : "Search failed."),
    onSuccess: (data) => {
      setResults(data.chunks);
      setCompare(null);
      setError(null);
    },
  });

  const compareMutation = useMutation({
    // Backend returns an object {dense: [...], bm25: [...], hybrid: [...]}, not an array.
    mutationFn: (values: SearchValues) =>
      api<Record<string, RetrievalResult[]>>(
        `/api/v1/workspaces/${effectiveWorkspaceId}/retrieval/playground/compare`,
        {
          body: {
            knowledge_base_id: kbId || undefined,
            query: values.query,
            top_k: values.top_k,
            workspace_id: effectiveWorkspaceId,
          },
          method: "POST",
        },
      ),
    onError: (err) => setError(err instanceof ApiRequestError ? err.message : "Comparison failed."),
    onSuccess: (data) => {
      setCompare(Object.entries(data).map(([mode, results]) => ({ mode, results })));
      setResults(null);
      setError(null);
    },
  });

  const submit = (values: SearchValues) => {
    if (!effectiveWorkspaceId) {
      setError("Select a workspace first.");
      return;
    }
    if (!kbId) {
      setError("Select a knowledge base first.");
      return;
    }
    searchMutation.mutate(values);
  };

  const runCompare = () => {
    const values = form.getValues();
    if (!values.query.trim()) {
      setError("Enter a query to compare.");
      return;
    }
    if (!effectiveWorkspaceId) {
      setError("Select a workspace first.");
      return;
    }
    if (!kbId) {
      setError("Select a knowledge base first.");
      return;
    }
    compareMutation.mutate(values);
  };

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Retrieval playground</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={form.handleSubmit(submit)} className="space-y-4" noValidate>
            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-1.5">
                <label htmlFor="pg-ws" className="text-sm font-medium">
                  Workspace
                </label>
                <select
                  id="pg-ws"
                  value={workspaceId}
                  onChange={(e) => {
                    setWorkspaceId(e.target.value);
                    setKbId("");
                  }}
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
              <div className="space-y-1.5">
                <label htmlFor="pg-kb" className="text-sm font-medium">
                  Knowledge base
                </label>
                <select
                  id="pg-kb"
                  value={kbId}
                  onChange={(e) => setKbId(e.target.value)}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <option value="">Select a knowledge base</option>
                  {knowledgeBases.data?.map((k) => (
                    <option key={k.id} value={k.id}>
                      {k.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <label htmlFor="pg-query" className="text-sm font-medium">
                  Query
                </label>
                <Input id="pg-query" placeholder="What are you looking for?" {...form.register("query")} />
                {form.formState.errors.query && (
                  <p role="alert" className="text-sm text-destructive">
                    {form.formState.errors.query.message}
                  </p>
                )}
              </div>
              <div className="space-y-1.5">
                <label htmlFor="pg-mode" className="text-sm font-medium">
                  Mode
                </label>
                <select
                  id="pg-mode"
                  {...form.register("mode")}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <option value="dense">Dense (vector)</option>
                  <option value="bm25">BM25 (keyword)</option>
                  <option value="hybrid">Hybrid</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label htmlFor="pg-topk" className="text-sm font-medium">
                    Top K
                  </label>
                  <Input id="pg-topk" type="number" min={1} max={50} {...form.register("top_k")} />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="pg-threshold" className="text-sm font-medium">
                    Score threshold
                  </label>
                  <Input
                    id="pg-threshold"
                    type="number"
                    step={0.05}
                    min={0}
                    max={1}
                    {...form.register("threshold")}
                    aria-describedby="threshold-help"
                  />
                  <p id="threshold-help" className="text-xs text-muted-foreground">
                    Client-side display filter (0–1).
                  </p>
                </div>
              </div>
            </div>
            {error && (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={searchMutation.isPending}>
                {searchMutation.isPending ? "Searching…" : "Search"}
              </Button>
              <Button type="button" variant="outline" onClick={runCompare} disabled={compareMutation.isPending}>
                {compareMutation.isPending ? "Comparing…" : "Compare dense vs BM25 vs hybrid"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {searchMutation.isPending || compareMutation.isPending ? (
        <LoadingSkeleton rows={3} />
      ) : results ? (
        <ResultsTable title={`Results (${form.getValues("mode")})`} results={results} threshold={form.getValues("threshold")} />
      ) : compare ? (
        <Tabs defaultValue={compare[0]?.mode ?? "dense"} className="space-y-4">
          <TabsList aria-label="Compare modes">
            {MODES.map((m) => (
              <TabsTrigger key={m} value={m}>
                {m}
              </TabsTrigger>
            ))}
          </TabsList>
          {MODES.map((m) => {
            const entry = compare.find((c) => c.mode === m);
            return (
              <TabsContent key={m} value={m}>
                {entry ? (
                  <ResultsTable title={`Results (${m})`} results={entry.results} threshold={form.getValues("threshold")} />
                ) : (
                  <EmptyState title={`No ${m} results`} description="The comparison returned no results for this mode." />
                )}
              </TabsContent>
            );
          })}
        </Tabs>
      ) : (
        <EmptyState title="No results yet" description="Run a search or a comparison to see retrieved chunks with scores." />
      )}
    </div>
  );
}

function ResultsTable({ results, threshold, title }: { results: RetrievalResult[]; threshold: number; title: string }) {
  const visible = results.filter((r) => r.score >= threshold);
  if (visible.length === 0) {
    return (
      <EmptyState
        title="No results above the threshold"
        description={`No chunks scored at or above ${threshold}. Lower the threshold or try a different query.`}
      />
    );
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <DataTable
          columns={[
            { key: "score", label: "Score" },
            { key: "document", label: "Document" },
            { key: "page", label: "Page" },
            { key: "snippet", label: "Snippet" },
          ]}
          rows={visible.map((r) => ({
            document: <span className="font-medium">{r.document_name ?? r.document_id ?? "—"}</span>,
            page: r.page_number ?? "—",
            score: r.score.toFixed(3),
            snippet: <span className="line-clamp-3 max-w-md">{r.text}</span>,
          }))}
        />
      </CardContent>
    </Card>
  );
}
