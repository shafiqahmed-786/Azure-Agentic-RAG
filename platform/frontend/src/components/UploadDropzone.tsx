"use client";

import { UploadCloud } from "lucide-react";
import { useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { Button } from "./ui/button";

export const ACCEPTED_TYPES = [".pdf", ".txt", ".md", ".docx", ".csv"];
export const MAX_FILE_SIZE_MB = 25; // Must match backend MAX_UPLOAD_MB default (25).

export function UploadDropzone({
  disabled,
  onFiles,
}: {
  disabled?: boolean;
  onFiles: (files: File[]) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const validate = (files: File[]): File[] => {
    const valid: File[] = [];
    for (const f of files) {
      const ext = `.${f.name.split(".").pop()?.toLowerCase() ?? ""}`;
      if (!ACCEPTED_TYPES.includes(ext)) {
        setError(`"${f.name}" is not a supported type. Accepted: ${ACCEPTED_TYPES.join(", ")}.`);
        continue;
      }
      if (f.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
        setError(`"${f.name}" exceeds the ${MAX_FILE_SIZE_MB} MB size limit.`);
        continue;
      }
      valid.push(f);
    }
    if (valid.length > 0) setError(null);
    return valid;
  };

  const handleFiles = (list: FileList | null) => {
    if (!list) return;
    const valid = validate(Array.from(list));
    if (valid.length > 0) onFiles(valid);
  };

  return (
    <div>
      <div
        role="button"
        tabIndex={0}
        aria-label="Upload files"
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") inputRef.current?.click();
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
        className={cn(
          "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-8 text-center transition-colors",
          dragging ? "border-primary bg-accent" : "border-border hover:bg-accent/50",
          disabled && "cursor-not-allowed opacity-50",
        )}
      >
        <UploadCloud className="h-8 w-8 text-muted-foreground" aria-hidden="true" />
        <p className="text-sm font-medium">Drag files here, or click to browse</p>
        <p className="text-xs text-muted-foreground">
          Accepted: {ACCEPTED_TYPES.join(", ")} · Max {MAX_FILE_SIZE_MB} MB per file
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPTED_TYPES.join(",")}
          className="hidden"
          disabled={disabled}
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <Button type="button" variant="outline" size="sm" disabled={disabled}>
          Choose files
        </Button>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
