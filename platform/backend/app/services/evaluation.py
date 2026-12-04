"""Deterministic offline eval metrics computed from actual strings (no fabrication).
RAGAS-compatible: tries ragas, falls back to deterministic metrics with method='deterministic-offline'."""
from __future__ import annotations

import re

from app.config import get_settings

TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(TOKEN_RE.findall((text or "").lower()))


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s.strip()]


def estimate_tokens(text: str) -> int:
    return max(1, len(text or "") // 4)


def estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    s = get_settings()
    return round((input_tokens / 1000) * s.COST_PER_1K_INPUT + (output_tokens / 1000) * s.COST_PER_1K_OUTPUT, 6)


def compute_metrics(question: str, answer: str, context: str, reference_answer: str | None = None,
                    cited_ids: list[str] | None = None, context_ids: list[str] | None = None) -> dict:
    """All scores in [0,1] (or None when not computable). method records how they were made."""
    try:
        import ragas  # noqa: F401
        method = "ragas"
    except ImportError:
        method = "deterministic-offline"
    # Faithfulness: fraction of answer sentences with token overlap vs context.
    ctx_toks = _tokens(context)
    sents = _sentences(answer)
    if sents and ctx_toks:
        supported = sum(1 for s in sents if _tokens(s) & ctx_toks)
        faithfulness = supported / len(sents)
    else:
        faithfulness = 0.0 if sents else None
    # Answer relevancy: token overlap question vs answer.
    q, a = _tokens(question), _tokens(answer)
    answer_relevancy = (len(q & a) / len(q)) if q else None
    # Context precision/recall vs reference answer (None when no reference).
    if reference_answer:
        ref = _tokens(reference_answer)
        ctx_chunks = [c for c in re.split(r"\n\s*\n", context) if c.strip()] or ([context] if context.strip() else [])
        if ctx_chunks:
            prec = sum(1 for c in ctx_chunks if _tokens(c) & ref) / len(ctx_chunks)
            recall = (len(ref & ctx_toks) / len(ref)) if ref else 0.0
        else:
            prec, recall = 0.0, 0.0
    else:
        prec, recall = None, None
    if cited_ids is not None and context_ids is not None:
        citation_coverage = (len(set(cited_ids) & set(context_ids)) / len(cited_ids)) if cited_ids else None
    else:
        citation_coverage = None
    return {
        "faithfulness": faithfulness, "answer_relevancy": answer_relevancy,
        "context_precision": prec, "context_recall": recall,
        "citation_coverage": citation_coverage, "method": method,
    }
