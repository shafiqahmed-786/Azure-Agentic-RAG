"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { Play, Plus } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { DataTable } from "@/components/DataTable";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { StatCard } from "@/components/StatCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ApiRequestError, api } from "@/lib/api";
import { formatMs } from "@/lib/utils";
import type { EvalDataset, EvalQuestion, EvalResultOut, EvalRun, KnowledgeBase, Workspace } from "@/lib/types";

// Backend EvalDatasetCreate is {name, workspace_id} only — no description.
const datasetSchema = z.object({
  name: z.string().min(1, "Dataset name is required."),
});

export default function EvaluationPage() {
  const queryClient = useQueryClient();
  const [workspaceId, setWorkspaceId] = useState("");
  const [datasetId, setDatasetId] = useState("");
  const [kbId, setKbId] = useState("");
  const [runId, setRunId] = useState<string | null>(null);
  const [runData, setRunData] = useState<EvalRun | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const workspaces = useQuery({
    queryFn: () => api<Workspace[]>("/api/v1/workspaces"),
    queryKey: ["workspaces"],
  });
  const effectiveWorkspaceId = workspaceId || workspaces.data?.[0]?.id || "";
  const datasets = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () => api<EvalDataset[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/evaluations/datasets`),
    queryKey: ["eval-datasets", effectiveWorkspaceId],
  });
  const knowledgeBases = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () => api<KnowledgeBase[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/knowledge-bases`),
    queryKey: ["knowledge-bases", effectiveWorkspaceId],
  });
  // Backend has no GET /runs/{run_id}: run_eval is synchronous and returns the
  // completed run; per-query rows come from GET /runs/{run_id}/results.
  const results = useQuery({
    enabled: runId !== null && effectiveWorkspaceId !== "",
    queryFn: () =>
      api<EvalResultOut[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/evaluations/runs/${runId}/results`),
    queryKey: ["eval-run-results", effectiveWorkspaceId, runId],
  });
  const questions = useQuery({
    enabled: datasetId !== "" && effectiveWorkspaceId !== "",
    queryFn: () =>
      api<EvalQuestion[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/evaluations/datasets/${datasetId}/questions`),
    queryKey: ["eval-questions", effectiveWorkspaceId, datasetId],
  });

  const form = useForm<z.infer<typeof datasetSchema>>({ resolver: zodResolver(datasetSchema) });

  const createDataset = useMutation({
    mutationFn: (values: z.infer<typeof datasetSchema>) =>
      api<EvalDataset>(`/api/v1/workspaces/${effectiveWorkspaceId}/evaluations/datasets`, {
        body: { name: values.name, workspace_id: effectiveWorkspaceId },
        method: "POST",
      }),
    onError: (err) => setError(err instanceof ApiRequestError ? err.message : "Could not create dataset."),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["eval-datasets", effectiveWorkspaceId] });
      setCreateOpen(false);
      form.reset();
    },
  });

  const runEval = useMutation({
    // Backend EvalRunCreate is {dataset_id, config}; knowledge_base_id is not a field.
    mutationFn: () =>
      api<EvalRun>(`/api/v1/workspaces/${effectiveWorkspaceId}/evaluations/runs`, {
        body: { config: {}, dataset_id: datasetId },
        method: "POST",
      }),
    onError: (err) => setError(err instanceof ApiRequestError ? err.message : "Could not start evaluation run."),
    onSuccess: (r) => {
      setRunId(r.id);
      setRunData(r);
      setError(null);
    },
  });

  const questionById = new Map((questions.data ?? []).map((q) => [q.id, q.question]));
  const avg = (vals: (number | null | undefined)[]) => {
    const xs = vals.filter((v): v is number => typeof v === "number");
    return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null;
  };
  const metricEntries: [string, number | null][] = results.data
    ? [
        ["Faithfulness", avg(results.data.map((r) => r.faithfulness))],
        ["Answer relevancy", avg(results.data.map((r) => r.answer_relevancy))],
        ["Context precision", avg(results.data.map((r) => r.context_precision))],
        ["Context recall", avg(results.data.map((r) => r.context_recall))],
      ]
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm text-muted-foreground">
          Run an evaluation dataset against a knowledge base and inspect per-query results.
        </p>
        <Button onClick={() => setCreateOpen(true)}>
          <Plus className="h-4 w-4" aria-hidden="true" /> New dataset
        </Button>
      </div>

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Run evaluation</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            <div className="space-y-1.5">
              <label htmlFor="eval-ws" className="text-sm font-medium">
                Workspace
              </label>
              <select
                id="eval-ws"
                value={workspaceId}
                onChange={(e) => {
                  setWorkspaceId(e.target.value);
                  setDatasetId("");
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
              <label htmlFor="eval-dataset" className="text-sm font-medium">
                Dataset
              </label>
              <select
                id="eval-dataset"
                value={datasetId}
                onChange={(e) => setDatasetId(e.target.value)}
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <option value="">Select a dataset</option>
                {datasets.data?.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1.5">
              <label htmlFor="eval-kb" className="text-sm font-medium">
                Knowledge base
              </label>
              <select
                id="eval-kb"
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
          </div>
          <Button
            onClick={() => runEval.mutate()}
            disabled={!effectiveWorkspaceId || !datasetId || !kbId || runEval.isPending}
          >
            <Play className="h-4 w-4" aria-hidden="true" />
            {runEval.isPending ? "Starting…" : "Run evaluation"}
          </Button>
        </CardContent>
      </Card>

      {datasets.isLoading ? (
        <LoadingSkeleton rows={2} />
      ) : datasets.data && datasets.data.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Datasets</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2">
              {datasets.data.map((d) => (
                <li key={d.id} className="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
                  <span>
                    <span className="font-medium">{d.name}</span>
                  </span>
                  <span className="shrink-0 text-xs text-muted-foreground">{d.id.slice(0, 8)}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : (
        <EmptyState
          title={effectiveWorkspaceId ? "No datasets yet" : "Select a workspace"}
          description={
            effectiveWorkspaceId
              ? "Create a dataset to start evaluating retrieval quality."
              : "Select a workspace above to list its evaluation datasets."
          }
        />
      )}

      {results.isLoading && <LoadingSkeleton rows={3} />}
      {runData && (
        <div className="space-y-4">
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold">Run results</h2>
            <Badge variant={runData.status === "completed" ? "success" : runData.status === "failed" ? "destructive" : "secondary"}>
              {runData.status}
            </Badge>
          </div>
          {metricEntries.length > 0 && (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {metricEntries.map(([key, value]) => (
                <StatCard
                  key={key}
                  icon={Play}
                  label={key}
                  value={value !== null ? value.toFixed(3) : "—"}
                />
              ))}
            </div>
          )}
          {results.data && results.data.length > 0 ? (
            <DataTable
              columns={[
                { key: "question", label: "Question" },
                { key: "answer", label: "Answer" },
                { key: "score", label: "Faithfulness" },
                { key: "latency", label: "Latency" },
              ]}
              rows={results.data.map((r) => ({
                answer: <span className="line-clamp-3 max-w-md">{r.answer ?? "—"}</span>,
                latency: formatMs(r.latency_ms),
                question: <span className="max-w-md font-medium">{questionById.get(r.question_id) ?? r.question_id}</span>,
                score: r.faithfulness !== undefined && r.faithfulness !== null ? r.faithfulness.toFixed(3) : "—",
              }))}
            />
          ) : (
            <EmptyState
              title={runData.status === "completed" ? "No per-query results returned" : "Run in progress"}
              description="Per-query results will appear here when the run finishes."
            />
          )}
        </div>
      )}

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogHeader>
          <DialogTitle>Create evaluation dataset</DialogTitle>
          <DialogDescription>A dataset holds the questions an evaluation run answers and scores.</DialogDescription>
        </DialogHeader>
        <DialogContent>
          <form onSubmit={form.handleSubmit((v) => createDataset.mutate(v))} className="space-y-4" noValidate>
            <div className="space-y-1.5">
              <label htmlFor="ds-name" className="text-sm font-medium">
                Name
              </label>
              <Input id="ds-name" placeholder="Product FAQ eval" {...form.register("name")} />
              {form.formState.errors.name && (
                <p role="alert" className="text-sm text-destructive">
                  {form.formState.errors.name.message}
                </p>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={createDataset.isPending || !effectiveWorkspaceId}>
                {createDataset.isPending ? "Creating…" : "Create"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
