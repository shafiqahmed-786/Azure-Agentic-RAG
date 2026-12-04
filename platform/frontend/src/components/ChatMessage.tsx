"use client";

import { Check, Copy, RefreshCw, ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import type { ChatMessageItem, Citation } from "@/lib/types";
import { cn } from "@/lib/utils";
import { AgentTimeline } from "./AgentTimeline";
import { CitationChip } from "./CitationChip";
import { Button } from "./ui/button";

/**
 * Feedback is local-only: the API contract has no /chat/feedback endpoint
 * (backend routers not yet written at build time; contract lists no feedback
 * route). Thumbs are stored in component state only and labelled as such.
 */
export function ChatMessage({
  message,
  onOpenCitation,
  onRegenerate,
}: {
  message: ChatMessageItem;
  onOpenCitation: (citation: Citation) => void;
  onRegenerate?: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [feedback, setFeedback] = useState<"up" | "down" | null>(null);
  const isUser = message.role === "user";

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard unavailable; ignore.
    }
  };

  return (
    <div className={cn("flex flex-col gap-2 rounded-lg border p-4", isUser ? "bg-muted/40" : "bg-card")}>
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          {isUser ? "You" : "Assistant"}
          {message.trace_id ? ` · ${message.trace_id.slice(0, 8)}` : ""}
        </span>
        <div className="flex items-center gap-1">
          <Button aria-label="Copy message" onClick={() => void copy()} size="icon" variant="ghost" className="h-7 w-7">
            {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          </Button>
          {!isUser && onRegenerate && (
            <Button aria-label="Regenerate answer" onClick={onRegenerate} size="icon" variant="ghost" className="h-7 w-7">
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>
          )}
          {!isUser && (
            <span className="flex items-center gap-1" title="Feedback is stored locally only — no feedback endpoint exists in the API contract.">
              <Button
                aria-label="Helpful (local only)"
                onClick={() => setFeedback(feedback === "up" ? null : "up")}
                size="icon"
                variant="ghost"
                className={cn("h-7 w-7", feedback === "up" && "bg-accent text-accent-foreground")}
              >
                <ThumbsUp className="h-3.5 w-3.5" />
              </Button>
              <Button
                aria-label="Not helpful (local only)"
                onClick={() => setFeedback(feedback === "down" ? null : "down")}
                size="icon"
                variant="ghost"
                className={cn("h-7 w-7", feedback === "down" && "bg-accent text-accent-foreground")}
              >
                <ThumbsDown className="h-3.5 w-3.5" />
              </Button>
            </span>
          )}
        </div>
      </div>
      <div className="prose prose-sm dark:prose-invert max-w-none text-sm leading-relaxed">
        {isUser ? (
          <p className="whitespace-pre-wrap">{message.content}</p>
        ) : (
          <ReactMarkdown
            components={{
              code: ({ children, className }) => {
                const isBlock = (className ?? "").includes("language-");
                if (isBlock) {
                  return (
                    <pre className="overflow-x-auto rounded-md bg-muted p-3 text-xs">
                      <code className={className}>{children}</code>
                    </pre>
                  );
                }
                return <code className="rounded bg-muted px-1 py-0.5 text-xs">{children}</code>;
              },
              pre: ({ children }) => <>{children}</>,
            }}
          >
            {message.content}
          </ReactMarkdown>
        )}
      </div>
      {message.citations && message.citations.length > 0 && (
        <div className="flex flex-wrap gap-1.5" aria-label="Sources">
          {message.citations.map((c, i) => (
            <CitationChip key={`${c.chunk_id}-${i}`} citation={c} index={i} onOpen={onOpenCitation} />
          ))}
        </div>
      )}
      {message.agent_runs && message.agent_runs.length > 0 && <AgentTimeline runs={message.agent_runs} />}
    </div>
  );
}
