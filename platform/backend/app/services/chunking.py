"""Semantic-ish chunker: split on paragraphs/sentences, configurable size/overlap (chars).
Pure function, fully unit-testable."""
from __future__ import annotations

import re

SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def _sentences(paragraph: str) -> list[str]:
    parts = [s.strip() for s in SENTENCE_RE.split(paragraph.strip()) if s.strip()]
    return parts or ([paragraph.strip()] if paragraph.strip() else [])


def chunk_text(text: str, chunk_size: int = 1000, chunk_overlap: int = 200, page_number: int = 1) -> list[dict]:
    """Return list of {index, text, page_number}."""
    if not text or not text.strip():
        return []
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    overlap = max(0, min(chunk_overlap, chunk_size - 1)) if chunk_size > 1 else 0
    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    units: list[str] = []
    for p in paragraphs:
        units.extend(_sentences(p))
    chunks: list[str] = []
    current = ""
    for unit in units:
        if not current:
            current = unit
        elif len(current) + 1 + len(unit) <= chunk_size:
            current = f"{current} {unit}"
        else:
            chunks.append(current)
            # overlap: carry the tail of the previous chunk
            tail = current[-overlap:] if overlap else ""
            current = f"{tail} {unit}".strip() if tail else unit
            # a single unit longer than chunk_size: hard-split it
            while len(current) > chunk_size:
                chunks.append(current[:chunk_size])
                current = current[chunk_size - overlap:] if overlap else current[chunk_size:]
    if current:
        chunks.append(current)
    return [{"index": i, "text": c, "page_number": page_number} for i, c in enumerate(chunks) if c.strip()]
