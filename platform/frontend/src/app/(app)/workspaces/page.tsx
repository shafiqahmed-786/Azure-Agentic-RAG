"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ApiRequestError, api } from "@/lib/api";
import { formatDate } from "@/lib/utils";
import type { Workspace, WorkspaceMember } from "@/lib/types";

const createSchema = z.object({
  description: z.string().optional(),
  name: z.string().min(1, "Workspace name is required."),
});

const inviteSchema = z.object({
  email: z.string().email("Enter a valid email address."),
  role: z.enum(["viewer", "editor", "admin"]),
});

export default function WorkspacesPage() {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [inviteError, setInviteError] = useState<string | null>(null);

  const workspaces = useQuery({
    queryFn: () => api<Workspace[]>("/api/v1/workspaces"),
    queryKey: ["workspaces"],
  });

  const members = useQuery({
    enabled: selectedId !== null,
    queryFn: () => api<WorkspaceMember[]>(`/api/v1/workspaces/${selectedId}/members`),
    queryKey: ["workspaces", selectedId, "members"],
  });

  const createForm = useForm<z.infer<typeof createSchema>>({ resolver: zodResolver(createSchema) });
  const inviteForm = useForm<z.infer<typeof inviteSchema>>({
    defaultValues: { role: "viewer" },
    resolver: zodResolver(inviteSchema),
  });

  const createMutation = useMutation({
    mutationFn: (values: z.infer<typeof createSchema>) =>
      api<Workspace>("/api/v1/workspaces", { body: values, method: "POST" }),
    onError: (err) => setCreateError(err instanceof ApiRequestError ? err.message : "Could not create workspace."),
    onSuccess: (ws) => {
      void queryClient.invalidateQueries({ queryKey: ["workspaces"] });
      setCreateOpen(false);
      createForm.reset();
      setSelectedId(ws.id);
    },
  });

  const inviteMutation = useMutation({
    mutationFn: (values: z.infer<typeof inviteSchema>) =>
      api<WorkspaceMember>(`/api/v1/workspaces/${selectedId}/members`, { body: values, method: "POST" }),
    onError: (err) => setInviteError(err instanceof ApiRequestError ? err.message : "Could not add member."),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["workspaces", selectedId, "members"] });
      inviteForm.reset({ email: "", role: "viewer" });
      setInviteError(null);
    },
  });

  if (workspaces.isLoading) return <LoadingSkeleton rows={3} />;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <p className="text-sm text-muted-foreground">
          Workspaces group knowledge bases, documents and conversations. Select one to manage its members.
        </p>
        <Button onClick={() => setCreateOpen(true)}>
          <Plus className="h-4 w-4" aria-hidden="true" /> New workspace
        </Button>
      </div>

      {workspaces.isError && (
        <p role="alert" className="text-sm text-destructive">
          {workspaces.error instanceof Error ? workspaces.error.message : "Could not load workspaces."}
        </p>
      )}

      {workspaces.data && workspaces.data.length === 0 ? (
        <EmptyState
          title="No workspaces yet"
          description="Create your first workspace to start organising knowledge bases."
          action={
            <Button onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" aria-hidden="true" /> Create workspace
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {workspaces.data?.map((ws) => (
            <Card
              key={ws.id}
              className={selectedId === ws.id ? "cursor-pointer border-primary ring-1 ring-primary" : "cursor-pointer hover:bg-accent/40"}
              onClick={() => setSelectedId(ws.id)}
            >
              <CardHeader>
                <CardTitle className="text-base">{ws.name}</CardTitle>
                <CardDescription>{ws.description ?? "No description"}</CardDescription>
              </CardHeader>
              <CardContent>
                <p className="text-xs text-muted-foreground">Created {formatDate(ws.created_at)}</p>
                {selectedId === ws.id && <Badge className="mt-2">Selected</Badge>}
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {selectedId && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Members</CardTitle>
            <CardDescription>People with access to this workspace, with their roles.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {members.isLoading ? (
              <LoadingSkeleton rows={2} />
            ) : members.data && members.data.length > 0 ? (
              <ul className="space-y-2">
                {members.data.map((m) => (
                  <li key={m.id} className="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
                    <span className="truncate">
                      <span className="font-medium">{m.full_name ?? m.email ?? m.user_id}</span>
                      {m.email && m.full_name && <span className="text-muted-foreground"> · {m.email}</span>}
                    </span>
                    <Badge variant={m.role === "admin" ? "default" : "secondary"}>{m.role}</Badge>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">No members listed for this workspace.</p>
            )}

            <form
              onSubmit={inviteForm.handleSubmit((v) => inviteMutation.mutate(v))}
              className="flex flex-col gap-2 sm:flex-row sm:items-end"
              noValidate
            >
              <div className="flex-1 space-y-1.5">
                <label htmlFor="invite-email" className="text-sm font-medium">
                  Invite member by email
                </label>
                <Input id="invite-email" type="email" placeholder="colleague@company.com" {...inviteForm.register("email")} />
                {inviteForm.formState.errors.email && (
                  <p role="alert" className="text-sm text-destructive">
                    {inviteForm.formState.errors.email.message}
                  </p>
                )}
              </div>
              <div className="space-y-1.5">
                <label htmlFor="invite-role" className="text-sm font-medium">
                  Role
                </label>
                <select
                  id="invite-role"
                  {...inviteForm.register("role")}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <option value="viewer">Viewer</option>
                  <option value="editor">Editor</option>
                  <option value="admin">Admin</option>
                </select>
              </div>
              <Button type="submit" disabled={inviteMutation.isPending}>
                {inviteMutation.isPending ? "Adding…" : "Add member"}
              </Button>
            </form>
            {inviteError && (
              <p role="alert" className="text-sm text-destructive">
                {inviteError}
              </p>
            )}
          </CardContent>
        </Card>
      )}

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogHeader>
          <DialogTitle>Create workspace</DialogTitle>
          <DialogDescription>A workspace holds knowledge bases, documents and conversations.</DialogDescription>
        </DialogHeader>
        <DialogContent>
          <form
            onSubmit={createForm.handleSubmit((v) => createMutation.mutate(v))}
            className="space-y-4"
            noValidate
          >
            <div className="space-y-1.5">
              <label htmlFor="ws-name" className="text-sm font-medium">
                Name
              </label>
              <Input id="ws-name" placeholder="Research team" {...createForm.register("name")} />
              {createForm.formState.errors.name && (
                <p role="alert" className="text-sm text-destructive">
                  {createForm.formState.errors.name.message}
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <label htmlFor="ws-desc" className="text-sm font-medium">
                Description (optional)
              </label>
              <Input id="ws-desc" placeholder="What this workspace is for" {...createForm.register("description")} />
            </div>
            {createError && (
              <p role="alert" className="text-sm text-destructive">
                {createError}
              </p>
            )}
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
