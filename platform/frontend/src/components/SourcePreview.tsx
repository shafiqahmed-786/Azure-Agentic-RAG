"use client";

import { X } from "lucide-react";
import type { Citation } from "@/lib/types";
import { Button } from "./ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "./ui/card";

export function SourcePreview({
  citation,
  onClose,
}: {
  citation: Citation | null;
  onClose: () => void;
}) {
  if (!citation) return null;
  return (
    <Card className="shrink-0 border-l-4 border-l-primary lg:w-80" aria-label="Source preview">
      <CardHeader className="flex flex-row items-start justify-between space-y-0 pb-2">
        <CardTitle className="text-sm font-semibold">Source</CardTitle>
        <Button aria-label="Close source preview" onClick={onClose} size="icon" variant="ghost" className="h-6 w-6">
          <X className="h-4 w-4" />
        </Button>
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        <p className="font-medium">{citation.document_name ?? citation.document_id ?? "Source"}</p>
        <p className="text-muted-foreground">
          {citation.page_number ? `Page ${citation.page_number}` : "Page not recorded"} · Chunk{" "}
          <code className="rounded bg-muted px-1 py-0.5 text-xs">{citation.chunk_id ?? "—"}</code> · Score{" "}
          {citation.score != null ? citation.score.toFixed(3) : "—"}
        </p>
        <blockquote className="rounded-md bg-muted p-3 text-sm leading-relaxed">{citation.text}</blockquote>
      </CardContent>
    </Card>
  );
}
