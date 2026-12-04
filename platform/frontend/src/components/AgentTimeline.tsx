import { CheckCircle2, Clock, Loader2, XCircle } from "lucide-react";
import type { AgentRunSummary } from "@/lib/types";
import { formatMs } from "@/lib/utils";
import { Badge } from "./ui/badge";

function statusIcon(status: string) {
  const s = status.toLowerCase();
  if (s === "completed" || s === "success" || s === "done")
    return <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden="true" />;
  if (s === "failed" || s === "error")
    return <XCircle className="h-4 w-4 text-destructive" aria-hidden="true" />;
  if (s === "running" || s === "in_progress")
    return <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" aria-hidden="true" />;
  return <Clock className="h-4 w-4 text-muted-foreground" aria-hidden="true" />;
}

export function AgentTimeline({ runs }: { runs: AgentRunSummary[] }) {
  if (runs.length === 0) return null;
  return (
    <div className="rounded-md border bg-muted/30 p-3" aria-label="Agent execution timeline">
      <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Agent execution</p>
      <ol className="space-y-1.5">
        {runs.map((run) => (
          <li key={run.agent_name} className="flex items-center gap-2 text-sm">
            {statusIcon(run.status)}
            <span className="font-medium">{run.agent_name}</span>
            <Badge variant="secondary">{run.status}</Badge>
            <span className="ml-auto text-xs text-muted-foreground">{formatMs(run.latency_ms)}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
