"use client";

import { FileText } from "lucide-react";
import type { Citation } from "@/lib/types";
import { Badge } from "./ui/badge";

export function CitationChip({
  citation,
  index,
  onOpen,
}: {
  citation: Citation;
  index: number;
  onOpen: (citation: Citation) => void;
}) {
  return (
    <button
      type="button"
      onClick={() => onOpen(citation)}
      title={`${citation.document_name ?? citation.document_id ?? "Source"}${citation.page_number ? `, page ${citation.page_number}` : ""} — score ${citation.score != null ? citation.score.toFixed(3) : "—"}`}
      aria-label={`Open source ${index + 1}: ${citation.document_name ?? citation.document_id ?? "Source"}`}
      className="inline-flex items-center gap-1 rounded-full border bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground transition-colors hover:bg-accent"
    >
      <FileText className="h-3 w-3" aria-hidden="true" />
      [{index + 1}] {citation.document_name ?? citation.document_id ?? "Source"}
      {citation.page_number ? ` · p.${citation.page_number}` : ""}
    </button>
  );
}

export function CitationBadge({ children }: { children: React.ReactNode }) {
  return <Badge variant="secondary">{children}</Badge>;
}
