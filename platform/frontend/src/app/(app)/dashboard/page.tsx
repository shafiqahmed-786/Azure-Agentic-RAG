"use client";

import { useQuery } from "@tanstack/react-query";
import { Clock, Database, FileText, MessagesSquare } from "lucide-react";
import Link from "next/link";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { StatCard } from "@/components/StatCard";
import { Button } from "@/components/ui/button";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { formatDate, formatMs } from "@/lib/utils";
import type { AnalyticsOverview, Conversation, KnowledgeBase, Workspace } from "@/lib/types";

export default function DashboardPage() {
  const workspaces = useQuery({
    queryFn: () => api<Workspace[]>("/api/v1/workspaces"),
    queryKey: ["workspaces"],
  });
  // Dashboard aggregates the first workspace (backend has no cross-workspace endpoints).
  const effectiveWorkspaceId = workspaces.data?.[0]?.id || "";
  const analytics = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () => api<AnalyticsOverview>(`/api/v1/workspaces/${effectiveWorkspaceId}/analytics/overview`),
    queryKey: ["analytics", "overview", effectiveWorkspaceId],
  });
  const conversations = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () => api<Conversation[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/chat/conversations`),
    queryKey: ["conversations", effectiveWorkspaceId],
  });
  const knowledgeBases = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () => api<KnowledgeBase[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/knowledge-bases`),
    queryKey: ["knowledge-bases", effectiveWorkspaceId],
  });

  const a = analytics.data;
  const isLoading =
    workspaces.isLoading || analytics.isLoading || conversations.isLoading || knowledgeBases.isLoading;

  if (isLoading) return <LoadingSkeleton rows={4} />;

  if (!effectiveWorkspaceId) {
    return (
      <EmptyState
        title="Select a workspace"
        description="Create a workspace first — analytics, conversations and knowledge bases are scoped to a workspace."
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

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard icon={MessagesSquare} label="Total queries" value={String(a?.counts.messages ?? 0)} />
        <StatCard icon={FileText} label="Documents indexed" value={String(a?.counts.documents ?? 0)} />
        <StatCard icon={Database} label="Conversations" value={String(a?.counts.conversations ?? 0)} />
        <StatCard icon={Clock} label="Avg latency" value={formatMs(a?.avg_latency_ms)} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <CardTitle className="text-base">Recent conversations</CardTitle>
            <Link href="/chat" className={buttonVariants({ size: "sm", variant: "link" })}>
              Open chat
            </Link>
          </CardHeader>
          <CardContent>
            {conversations.data && conversations.data.length > 0 ? (
              <ul className="space-y-2">
                {conversations.data.slice(0, 5).map((c) => (
                  <li key={c.id} className="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
                    <span className="truncate font-medium">{c.title ?? "Untitled conversation"}</span>
                    <span className="shrink-0 text-xs text-muted-foreground">{formatDate(c.updated_at ?? c.created_at)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                title="No conversations yet"
                description="Ask your first question in Chat to see it here."
                action={
                  <Link href="/chat" className={buttonVariants({ size: "sm" })}>
                    Start chatting
                  </Link>
                }
              />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <CardTitle className="text-base">Knowledge bases</CardTitle>
            <Link href="/knowledge-bases" className={buttonVariants({ size: "sm", variant: "link" })}>
              Manage
            </Link>
          </CardHeader>
          <CardContent>
            {knowledgeBases.data && knowledgeBases.data.length > 0 ? (
              <ul className="space-y-2">
                {knowledgeBases.data.slice(0, 5).map((kb) => (
                  <li key={kb.id} className="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
                    <span className="truncate font-medium">{kb.name}</span>
                    <span className="shrink-0 text-xs text-muted-foreground">
                      {kb.document_count ?? 0} document{(kb.document_count ?? 0) === 1 ? "" : "s"}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                title="No knowledge bases yet"
                description="Create a knowledge base, then upload documents to start retrieving."
                action={
                  <Link href="/knowledge-bases" className={buttonVariants({ size: "sm" })}>
                    Create knowledge base
                  </Link>
                }
              />
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
