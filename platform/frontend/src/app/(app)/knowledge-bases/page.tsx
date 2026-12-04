"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ApiRequestError, api } from "@/lib/api";
import { formatDate } from "@/lib/utils";
import type { KnowledgeBase, Workspace } from "@/lib/types";

const schema = z.object({
  description: z.string().optional(),
  name: z.string().min(1, "Knowledge base name is required."),
  workspace_id: z.string().min(1, "Choose a workspace."),
});

export default function KnowledgeBasesPage() {
  const queryClient = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [workspaceFilter, setWorkspaceFilter] = useState<string>("");

  const workspaces = useQuery({
    queryFn: () => api<Workspace[]>("/api/v1/workspaces"),
    queryKey: ["workspaces"],
  });
  // Effective workspace: the filter selection, else the first workspace.
  // No workspace at all -> query stays disabled and the empty state prompts selection.
  const effectiveWorkspaceId = workspaceFilter || workspaces.data?.[0]?.id || "";
  const knowledgeBases = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () =>
      api<KnowledgeBase[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/knowledge-bases`),
    queryKey: ["knowledge-bases", effectiveWorkspaceId],
  });

  const form = useForm<z.infer<typeof schema>>({
    defaultValues: { workspace_id: "" },
    resolver: zodResolver(schema),
  });

  const createMutation = useMutation({
    mutationFn: (values: z.infer<typeof schema>) =>
      api<KnowledgeBase>(`/api/v1/workspaces/${values.workspace_id}/knowledge-bases`, {
        body: { description: values.description ?? "", name: values.name },
        method: "POST",
      }),
    onError: (err) => setError(err instanceof ApiRequestError ? err.message : "Could not create knowledge base."),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
      setCreateOpen(false);
      form.reset({ description: "", name: "", workspace_id: "" });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: ({ id, workspaceId }: { id: string; workspaceId: string }) =>
      api(`/api/v1/workspaces/${workspaceId}/knowledge-bases/${id}`, { method: "DELETE" }),
    onError: (err) => setError(err instanceof ApiRequestError ? err.message : "Could not delete knowledge base."),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] }),
  });

  if (knowledgeBases.isLoading || workspaces.isLoading) return <LoadingSkeleton rows={3} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <label htmlFor="ws-filter" className="text-sm font-medium">
            Workspace
          </label>
          <select
            id="ws-filter"
            value={workspaceFilter}
            onChange={(e) => setWorkspaceFilter(e.target.value)}
            className="flex h-10 rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value="">All workspaces</option>
            {workspaces.data?.map((w) => (
              <option key={w.id} value={w.id}>
                {w.name}
              </option>
            ))}
          </select>
        </div>
        <Button onClick={() => setCreateOpen(true)}>
          <Plus className="h-4 w-4" aria-hidden="true" /> New knowledge base
        </Button>
      </div>

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}

      {knowledgeBases.data && knowledgeBases.data.length === 0 ? (
        <EmptyState
          title={effectiveWorkspaceId ? "No knowledge bases yet" : "Select a workspace"}
          description={
            effectiveWorkspaceId
              ? "Create a knowledge base to group documents for retrieval."
              : "Select a workspace above (or create one) to list its knowledge bases."
          }
          action={
            <Button onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" aria-hidden="true" /> Create knowledge base
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {knowledgeBases.data?.map((kb) => (
            <Card key={kb.id}>
              <CardHeader>
                <CardTitle className="text-base">{kb.name}</CardTitle>
                <CardDescription>{kb.description ?? "No description"}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2">
                <p className="text-sm text-muted-foreground">
                  {kb.document_count ?? 0} document{(kb.document_count ?? 0) === 1 ? "" : "s"} · Created{" "}
                  {formatDate(kb.created_at)}
                </p>
                <Button
                  variant="destructive"
                  size="sm"
                  disabled={deleteMutation.isPending}
                  onClick={() => {
                    if (window.confirm(`Delete knowledge base "${kb.name}"? This also removes its documents.`)) {
                      deleteMutation.mutate({ id: kb.id, workspaceId: kb.workspace_id });
                    }
                  }}
                >
                  <Trash2 className="h-4 w-4" aria-hidden="true" /> Delete
                </Button>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogHeader>
          <DialogTitle>Create knowledge base</DialogTitle>
          <DialogDescription>Documents uploaded to this knowledge base become searchable.</DialogDescription>
        </DialogHeader>
        <DialogContent>
          <form onSubmit={form.handleSubmit((v) => createMutation.mutate(v))} className="space-y-4" noValidate>
            <div className="space-y-1.5">
              <label htmlFor="kb-name" className="text-sm font-medium">
                Name
              </label>
              <Input id="kb-name" placeholder="Product documentation" {...form.register("name")} />
              {form.formState.errors.name && (
                <p role="alert" className="text-sm text-destructive">
                  {form.formState.errors.name.message}
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <label htmlFor="kb-desc" className="text-sm font-medium">
                Description (optional)
              </label>
              <Input id="kb-desc" placeholder="What this knowledge base covers" {...form.register("description")} />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="kb-ws" className="text-sm font-medium">
                Workspace
              </label>
              <select
                id="kb-ws"
                {...form.register("workspace_id")}
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <option value="">Select a workspace</option>
                {workspaces.data?.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name}
                  </option>
                ))}
              </select>
              {form.formState.errors.workspace_id && (
                <p role="alert" className="text-sm text-destructive">
                  {form.formState.errors.workspace_id.message}
                </p>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={createMutation.isPending}>
                {createMutation.isPending ? "Creating…" : "Create"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
