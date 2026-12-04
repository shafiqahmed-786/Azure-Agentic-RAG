"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, Search, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { DataTable } from "@/components/DataTable";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { UploadDropzone } from "@/components/UploadDropzone";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ApiRequestError, api, apiUpload } from "@/lib/api";
import { formatBytes, formatDate } from "@/lib/utils";
import type { DocumentItem, DocumentStatus, KnowledgeBase, Workspace } from "@/lib/types";

function statusVariant(status: DocumentStatus): "default" | "secondary" | "success" | "warning" | "destructive" {
  switch (status) {
    case "indexed":
      return "success";
    case "processing":
      return "warning";
    case "failed":
      return "destructive";
    case "queued":
    default:
      return "secondary";
  }
}

export default function DocumentsPage() {
  const queryClient = useQueryClient();
  const [workspaceFilter, setWorkspaceFilter] = useState<string>("");
  const [kbFilter, setKbFilter] = useState<string>("");
  const [search, setSearch] = useState("");
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [selected, setSelected] = useState<DocumentItem | null>(null);

  const workspaces = useQuery({
    queryFn: () => api<Workspace[]>("/api/v1/workspaces"),
    queryKey: ["workspaces"],
  });
  const effectiveWorkspaceId = workspaceFilter || workspaces.data?.[0]?.id || "";
  const knowledgeBases = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () => api<KnowledgeBase[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/knowledge-bases`),
    queryKey: ["knowledge-bases", effectiveWorkspaceId],
  });
  const selectedKb = knowledgeBases.data?.find((k) => k.id === kbFilter);
  const documents = useQuery({
    enabled: kbFilter !== "" && !!selectedKb?.workspace_id,
    queryFn: () =>
      api<DocumentItem[]>(
        `/api/v1/workspaces/${selectedKb?.workspace_id}/knowledge-bases/${kbFilter}/documents`,
      ),
    queryKey: ["documents", selectedKb?.workspace_id, kbFilter],
    refetchInterval: (q) =>
      q.state.data?.some((d) => d.status === "queued" || d.status === "processing") ? 5000 : false,
  });

  const uploadMutation = useMutation({
    mutationFn: async (files: File[]) => {
      if (!kbFilter) throw new Error("Select a knowledge base before uploading.");
      const results: DocumentItem[] = [];
      for (const file of files) {
        const form = new FormData();
        form.append("file", file); // backend upload takes only the `file` multipart field
        results.push(
          await apiUpload<DocumentItem>(
            `/api/v1/workspaces/${selectedKb?.workspace_id}/knowledge-bases/${kbFilter}/documents`,
            form,
          ),
        );
      }
      return results;
    },
    onError: (err) =>
      setUploadError(err instanceof Error ? err.message : "Upload failed. Please try again."),
    onSuccess: () => {
      setUploadError(null);
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      api(`/api/v1/workspaces/${selectedKb?.workspace_id}/knowledge-bases/${kbFilter}/documents/${id}`, {
        method: "DELETE",
      }),
    onError: (err) => setActionError(err instanceof ApiRequestError ? err.message : "Could not delete document."),
    onSuccess: () => {
      setSelected(null);
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });

  const reindexMutation = useMutation({
    mutationFn: (id: string) =>
      api(`/api/v1/workspaces/${selectedKb?.workspace_id}/knowledge-bases/${kbFilter}/documents/${id}/reindex`, {
        method: "POST",
      }),
    onError: (err) => setActionError(err instanceof ApiRequestError ? err.message : "Could not re-index document."),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["documents"] }),
  });

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return documents.data ?? [];
    return (documents.data ?? []).filter((d) => d.filename.toLowerCase().includes(q));
  }, [documents.data, search]);

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Upload documents</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <div className="space-y-1.5">
              <label htmlFor="doc-ws" className="text-sm font-medium">
                Workspace
              </label>
              <select
                id="doc-ws"
                value={workspaceFilter}
                onChange={(e) => {
                  setWorkspaceFilter(e.target.value);
                  setKbFilter("");
                }}
                className="flex h-10 rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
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
              <label htmlFor="doc-kb" className="text-sm font-medium">
                Knowledge base
              </label>
              <select
                id="doc-kb"
                value={kbFilter}
                onChange={(e) => setKbFilter(e.target.value)}
                className="flex h-10 rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <option value="">Select a knowledge base</option>
                {knowledgeBases.data?.map((k) => (
                  <option key={k.id} value={k.id}>
                    {k.name}
                  </option>
                ))}
              </select>
            </div>
            {selectedKb && (
              <p className="text-sm text-muted-foreground">
                Workspace: {workspaces.data?.find((w) => w.id === selectedKb.workspace_id)?.name ?? selectedKb.workspace_id}
              </p>
            )}
          </div>
          <UploadDropzone disabled={!kbFilter || uploadMutation.isPending} onFiles={(files) => uploadMutation.mutate(files)} />
          {!kbFilter && <p className="text-sm text-muted-foreground">Select a knowledge base to enable upload.</p>}
          {uploadMutation.isPending && <p className="text-sm text-muted-foreground">Uploading…</p>}
          {uploadError && (
            <p role="alert" className="text-sm text-destructive">
              {uploadError}
            </p>
          )}
        </CardContent>
      </Card>

      <div className="flex items-center gap-2">
        <Search className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
        <Input
          aria-label="Search documents by name"
          placeholder="Search documents by name…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="max-w-sm"
        />
      </div>

      {actionError && (
        <p role="alert" className="text-sm text-destructive">
          {actionError}
        </p>
      )}

      {documents.isLoading ? (
        <LoadingSkeleton rows={4} />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No documents found"
          description={kbFilter ? "No documents in this knowledge base yet, or nothing matches your search." : "Select a knowledge base above, then upload documents."}
        />
      ) : (
        <DataTable
          columns={[
            { key: "name", label: "Name" },
            { key: "status", label: "Status" },
            { key: "size", label: "Size" },
            { key: "created", label: "Uploaded" },
            { key: "actions", label: "Actions" },
          ]}
          rows={filtered.map((d) => ({
            actions: (
              <span className="flex gap-1">
                <Button size="sm" variant="outline" onClick={() => setSelected(d)}>
                  Details
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={reindexMutation.isPending}
                  onClick={() => reindexMutation.mutate(d.id)}
                  aria-label={`Re-index ${d.filename}`}
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Re-index
                </Button>
                <Button
                  size="sm"
                  variant="destructive"
                  disabled={deleteMutation.isPending}
                  onClick={() => {
                    if (window.confirm(`Delete document "${d.filename}"?`)) deleteMutation.mutate(d.id);
                  }}
                  aria-label={`Delete ${d.filename}`}
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </span>
            ),
            created: formatDate(d.created_at),
            name: d.filename,
            size: formatBytes(d.size_bytes),
            status: <Badge variant={statusVariant(d.status)}>{d.status}</Badge>,
          }))}
        />
      )}

      {selected && (
        <Card aria-label="Document details">
          <CardHeader>
            <CardTitle className="text-base">Document details</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="grid gap-2 text-sm sm:grid-cols-2">
              <div><dt className="text-muted-foreground">Name</dt><dd className="font-medium">{selected.filename}</dd></div>
              <div><dt className="text-muted-foreground">Status</dt><dd><Badge variant={statusVariant(selected.status)}>{selected.status}</Badge></dd></div>
              <div><dt className="text-muted-foreground">Pages</dt><dd>{selected.page_count ?? "—"}</dd></div>
              <div><dt className="text-muted-foreground">Version</dt><dd>{selected.version ?? "—"}</dd></div>
              <div><dt className="text-muted-foreground">Size</dt><dd>{formatBytes(selected.size_bytes)}</dd></div>
              <div><dt className="text-muted-foreground">Type</dt><dd>{selected.content_type ?? "—"}</dd></div>
              <div><dt className="text-muted-foreground">Uploaded</dt><dd>{formatDate(selected.created_at)}</dd></div>
              <div><dt className="text-muted-foreground">ID</dt><dd className="break-all font-mono text-xs">{selected.id}</dd></div>
            </dl>
            {selected.error_message && (
              <p role="alert" className="mt-3 text-sm text-destructive">
                {selected.error_message}
              </p>
            )}
            <Button variant="outline" size="sm" className="mt-4" onClick={() => setSelected(null)}>
              Close details
            </Button>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
