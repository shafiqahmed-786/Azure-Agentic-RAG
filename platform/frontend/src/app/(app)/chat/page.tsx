"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Send, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { AgentTimeline } from "@/components/AgentTimeline";
import { ChatMessage } from "@/components/ChatMessage";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { SourcePreview } from "@/components/SourcePreview";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiRequestError, api, streamChat } from "@/lib/api";
import type {
  AgentRunSummary,
  ChatMessageItem,
  ChatResponse,
  Citation,
  Conversation,
  KnowledgeBase,
  Workspace,
} from "@/lib/types";
import { cn } from "@/lib/utils";

export default function ChatPage() {
  const queryClient = useQueryClient();
  const [workspaceId, setWorkspaceId] = useState("");
  const [kbId, setKbId] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [preview, setPreview] = useState<Citation | null>(null);
  const [liveRuns, setLiveRuns] = useState<AgentRunSummary[]>([]);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  const workspaces = useQuery({
    queryFn: () => api<Workspace[]>("/api/v1/workspaces"),
    queryKey: ["workspaces"],
  });
  // Backend has no POST /conversations: POST /chat auto-creates a conversation
  // when conversation_id is absent and returns its id. Effective workspace is
  // the selected one, else the first workspace.
  const effectiveWorkspaceId = workspaceId || workspaces.data?.[0]?.id || "";
  const knowledgeBases = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () =>
      api<KnowledgeBase[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/knowledge-bases`),
    queryKey: ["knowledge-bases", effectiveWorkspaceId],
  });
  const conversations = useQuery({
    enabled: effectiveWorkspaceId !== "",
    queryFn: () => api<Conversation[]>(`/api/v1/workspaces/${effectiveWorkspaceId}/chat/conversations`),
    queryKey: ["conversations", effectiveWorkspaceId],
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      api<Conversation>(`/api/v1/workspaces/${effectiveWorkspaceId}/chat/conversations/${id}`, { body: { title }, method: "PATCH" }),
    onSuccess: () => {
      setRenamingId(null);
      void queryClient.invalidateQueries({ queryKey: ["conversations", effectiveWorkspaceId] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api(`/api/v1/workspaces/${effectiveWorkspaceId}/chat/conversations/${id}`, { method: "DELETE" }),
    onSuccess: (_, id) => {
      if (id === conversationId) {
        setConversationId(null);
        setMessages([]);
      }
      void queryClient.invalidateQueries({ queryKey: ["conversations", effectiveWorkspaceId] });
    },
  });

  const startNew = () => {
    setConversationId(null);
    setMessages([]);
    setPreview(null);
    setLiveRuns([]);
    setStreamError(null);
  };

  const send = async (text: string) => {
    const message = text.trim();
    if (!message || streaming) return;
    if (!effectiveWorkspaceId) {
      setStreamError("Select a workspace first.");
      return;
    }
    setStreamError(null);
    setLiveRuns([]);
    setPreview(null);

    // Backend auto-creates the conversation on POST /chat; its id comes back
    // in the stream "done" event / non-streaming response.
    const convId = conversationId;

    const userMsg: ChatMessageItem = {
      content: message,
      id: `u-${Date.now()}`,
      role: "user",
    };
    const assistantId = `a-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      userMsg,
      { content: "", id: assistantId, role: "assistant" },
    ]);
    setInput("");
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;
    let streamedAnswer = "";
    let streamedCitations: Citation[] = [];
    let streamedRuns: AgentRunSummary[] = [];
    let traceId: string | undefined;

    try {
      await streamChat(
        {
          conversation_id: convId,
          knowledge_base_id: kbId || undefined,
          message,
          workspace_id: effectiveWorkspaceId,
        },
        (event, data) => {
          if (event === "token") {
            const token = typeof data.token === "string" ? data.token : typeof data.text === "string" ? data.text : "";
            streamedAnswer += token;
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, content: streamedAnswer } : m)),
            );
          } else if (event === "agent_start") {
            const name =
              typeof data.agent === "string" ? data.agent
              : typeof data.agent_name === "string" ? data.agent_name
              : "agent";
            streamedRuns = [...streamedRuns, { agent_name: name, latency_ms: 0, status: "running" }];
            setLiveRuns(streamedRuns);
          } else if (event === "agent_end") {
            const name =
              typeof data.agent === "string" ? data.agent
              : typeof data.agent_name === "string" ? data.agent_name
              : "";
            const latency = typeof data.latency_ms === "number" ? data.latency_ms : 0;
            streamedRuns = streamedRuns.map((r) =>
              r.agent_name === name ? { ...r, latency_ms: latency, status: "completed" } : r,
            );
            setLiveRuns(streamedRuns);
          } else if (event === "citation") {
            const c = data as unknown as Citation;
            if (c.chunk_id) {
              streamedCitations = [...streamedCitations, c];
              setMessages((prev) =>
                prev.map((m) => (m.id === assistantId ? { ...m, citations: streamedCitations } : m)),
              );
            }
          } else if (event === "done") {
            if (typeof data.trace_id === "string") traceId = data.trace_id;
            if (typeof data.conversation_id === "string") {
              setConversationId(data.conversation_id);
              void queryClient.invalidateQueries({ queryKey: ["conversations", effectiveWorkspaceId] });
            }
            if (typeof data.answer === "string" && !streamedAnswer) streamedAnswer = data.answer;
            if (Array.isArray(data.citations)) streamedCitations = data.citations as Citation[];
            if (Array.isArray(data.agent_runs)) streamedRuns = data.agent_runs as AgentRunSummary[];
          } else if (event === "error") {
            throw new Error(typeof data.detail === "string" ? data.detail : "Streaming failed.");
          }
        },
        controller.signal,
      );
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        // User stopped generation; keep what streamed.
      } else {
        setStreamError(err instanceof Error ? err.message : "Chat request failed.");
        // Fall back to the non-streaming endpoint once if the stream itself failed before any token.
        if (!streamedAnswer) {
          try {
            const res = await api<ChatResponse>(`/api/v1/workspaces/${effectiveWorkspaceId}/chat`, {
              body: {
                conversation_id: convId,
                knowledge_base_id: kbId || undefined,
                message,
                workspace_id: effectiveWorkspaceId,
              },
              method: "POST",
            });
            if (res.conversation_id) {
              setConversationId(res.conversation_id);
              void queryClient.invalidateQueries({ queryKey: ["conversations", effectiveWorkspaceId] });
            }
            streamedAnswer = res.answer;
            streamedCitations = res.citations;
            streamedRuns = res.agent_runs;
            traceId = res.trace_id;
            setStreamError(null);
          } catch (fallbackErr) {
            setStreamError(fallbackErr instanceof ApiRequestError ? fallbackErr.message : "Chat request failed.");
          }
        }
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? {
                ...m,
                agent_runs: streamedRuns,
                citations: streamedCitations,
                content: streamedAnswer || "(No answer returned.)",
                trace_id: traceId,
              }
            : m,
        ),
      );
      setLiveRuns(streamedRuns);
    }
  };

  const regenerate = () => {
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    if (!lastUser) return;
    // Remove the last assistant message, then re-send the last user message.
    setMessages((prev) => {
      const idx = prev.map((m) => m.role).lastIndexOf("assistant");
      if (idx === -1) return prev;
      return prev.slice(0, idx);
    });
    void send(lastUser.content);
  };

  const activeConversation = conversations.data?.find((c) => c.id === conversationId);

  return (
    <div className="flex flex-col gap-4 lg:flex-row">
      {/* Conversation list */}
      <aside className="w-full shrink-0 space-y-3 lg:w-64" aria-label="Conversations">
        <Button className="w-full" onClick={startNew}>
          <Plus className="h-4 w-4" aria-hidden="true" /> New conversation
        </Button>
        {conversations.isLoading ? (
          <LoadingSkeleton rows={3} />
        ) : conversations.data && conversations.data.length > 0 ? (
          <ul className="space-y-1">
            {conversations.data.map((c) => (
              <li
                key={c.id}
                className={cn(
                  "group flex items-center gap-1 rounded-md border px-2 py-2 text-sm",
                  c.id === conversationId ? "border-primary bg-accent" : "hover:bg-accent/50",
                )}
              >
                {renamingId === c.id ? (
                  <form
                    className="flex flex-1 gap-1"
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (renameValue.trim()) renameMutation.mutate({ id: c.id, title: renameValue.trim() });
                    }}
                  >
                    <Input
                      aria-label="Conversation title"
                      autoFocus
                      value={renameValue}
                      onChange={(e) => setRenameValue(e.target.value)}
                      className="h-7"
                    />
                    <Button size="sm" type="submit" className="h-7">
                      Save
                    </Button>
                  </form>
                ) : (
                  <>
                    <button
                      type="button"
                      className="min-w-0 flex-1 truncate text-left font-medium"
                      onClick={() => {
                        setConversationId(c.id);
                        setMessages([]);
                        setPreview(null);
                      }}
                    >
                      {c.title ?? "Untitled conversation"}
                    </button>
                    <Button
                      aria-label={`Rename ${c.title ?? "conversation"}`}
                      size="icon"
                      variant="ghost"
                      className="h-6 w-6 shrink-0"
                      onClick={() => {
                        setRenamingId(c.id);
                        setRenameValue(c.title ?? "");
                      }}
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      aria-label={`Delete ${c.title ?? "conversation"}`}
                      size="icon"
                      variant="ghost"
                      className="h-6 w-6 shrink-0"
                      onClick={() => {
                        if (window.confirm("Delete this conversation?")) deleteMutation.mutate(c.id);
                      }}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No conversations yet.</p>
        )}
      </aside>

      {/* Chat main */}
      <div className="min-w-0 flex-1 space-y-4">
        <div className="flex flex-col gap-2 sm:flex-row">
          <div className="flex-1 space-y-1.5">
            <label htmlFor="chat-ws" className="text-sm font-medium">
              Workspace
            </label>
            <select
              id="chat-ws"
              value={workspaceId}
              onChange={(e) => {
                setWorkspaceId(e.target.value);
                setKbId("");
              }}
              className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <option value="">All workspaces</option>
              {workspaces.data?.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
                </option>
              ))}
            </select>
          </div>
          <div className="flex-1 space-y-1.5">
            <label htmlFor="chat-kb" className="text-sm font-medium">
              Knowledge base
            </label>
            <select
              id="chat-kb"
              value={kbId}
              onChange={(e) => setKbId(e.target.value)}
              className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <option value="">All knowledge bases</option>
              {knowledgeBases.data?.map((k) => (
                <option key={k.id} value={k.id}>
                  {k.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex gap-4">
          <div className="min-w-0 flex-1 space-y-4">
            {messages.length === 0 ? (
              <EmptyState
                title={activeConversation ? activeConversation.title ?? "Conversation" : "Start a conversation"}
                description="Ask a question about your documents. Answers stream in with citations and an agent execution timeline."
              />
            ) : (
              messages.map((m) => (
                <ChatMessage
                  key={m.id}
                  message={m}
                  onOpenCitation={setPreview}
                  onRegenerate={m.role === "assistant" ? regenerate : undefined}
                />
              ))
            )}
            {streaming && liveRuns.length > 0 && <AgentTimeline runs={liveRuns} />}
            {streaming && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => abortRef.current?.abort()}
              >
                Stop generating
              </Button>
            )}
            {streamError && (
              <p role="alert" className="text-sm text-destructive">
                {streamError}
              </p>
            )}
            {messages.length > 0 && messages[messages.length - 1]?.trace_id && (
              <p className="text-xs text-muted-foreground">
                Trace ID: <code className="font-mono">{messages[messages.length - 1]?.trace_id}</code> ·{" "}
                <Badge variant="secondary">View in Agents</Badge>
              </p>
            )}
          </div>
          <SourcePreview citation={preview} onClose={() => setPreview(null)} />
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void send(input);
          }}
          className="flex gap-2"
        >
          <Input
            aria-label="Your question"
            placeholder="Ask about your documents…"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={streaming}
          />
          <Button type="submit" disabled={streaming || !input.trim()} aria-label="Send message">
            <Send className="h-4 w-4" aria-hidden="true" />
            <span className="hidden sm:inline">Send</span>
          </Button>
        </form>
      </div>
    </div>
  );
}
