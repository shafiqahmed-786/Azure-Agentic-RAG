"""Retrieval: pure-python BM25, dense via vector store, hybrid RRF (k=60),
query rewrite, dedup, deterministic local rerank (heuristic, NOT a cross-encoder),
threshold filter, context compression. Playground compare."""
from __future__ import annotations

import hashlib
import math
import re
import time
from dataclasses import dataclass, field

TOKEN_RE = re.compile(r"[a-z0-9]+")
SYNONYMS = {
    "covid": ["coronavirus", "sars-cov-2"], "price": ["cost", "value"],
    "death": ["deaths", "mortality"], "state": ["states"],
}
FILLER = {"please", "could", "you", "tell", "me", "about", "the", "a", "an", "what", "is", "are", "how", "why"}


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def query_rewrite(query: str) -> str:
    toks = tokenize(query)
    expanded = []
    for t in toks:
        expanded.append(t)
        expanded.extend(SYNONYMS.get(t, []))
    core = [t for t in expanded if t not in FILLER] or expanded
    return " ".join(dict.fromkeys(core))


class BM25:
    def __init__(self, docs: list[dict]):
        self.docs = docs
        self.doc_lens = [len(tokenize(d.get("text", ""))) for d in docs]
        self.avg_len = sum(self.doc_lens) / len(self.doc_lens) if self.doc_lens else 0
        self.df: dict[str, int] = {}
        for d in docs:
            for t in set(tokenize(d.get("text", ""))):
                self.df[t] = self.df.get(t, 0) + 1
        self.n = len(docs)

    def score(self, query: str) -> list[tuple[float, dict]]:
        qtoks = tokenize(query)
        out = []
        for i, doc in enumerate(self.docs):
            toks = tokenize(doc.get("text", ""))
            tf: dict[str, int] = {}
            for t in toks:
                tf[t] = tf.get(t, 0) + 1
            dl = self.doc_lens[i] or 1
            s = 0.0
            for t in set(qtoks):
                if t not in tf:
                    continue
                idf = math.log(1 + (self.n - self.df.get(t, 0) + 0.5) / (self.df.get(t, 0) + 0.5))
                s += idf * (tf[t] * 2.0) / (tf[t] + 1.2 * (1 - 0.75 + 0.75 * dl / (self.avg_len or 1)))
            out.append((s, doc))
        out.sort(key=lambda x: x[0], reverse=True)
        return out


def rrf_fuse(ranked_lists: list[list[dict]], k: int = 60) -> list[dict]:
    scores: dict[str, float] = {}
    by_id: dict[str, dict] = {}
    for lst in ranked_lists:
        for rank, item in enumerate(lst):
            cid = item.get("chunk_id") or item.get("id") or hashlib.sha256(item.get("text", "").encode()).hexdigest()[:16]
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank + 1)
            by_id[cid] = item
    ordered = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    return [{**by_id[cid], "score": float(s), "chunk_id": cid} for cid, s in ordered]


def deduplicate(chunks: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out = []
    for c in chunks:
        key = c.get("chunk_id") or hashlib.sha256(c.get("text", "").encode()).hexdigest()
        h = hashlib.sha256(c.get("text", "").encode()).hexdigest()
        if key in seen or h in seen:
            continue
        seen.add(key); seen.add(h)
        out.append(c)
    return out


def rerank_local(query: str, chunks: list[dict]) -> list[dict]:
    """Deterministic LOCAL heuristic reranker (token overlap + position).
    This is NOT a cross-encoder; a cross-encoder path raises NotConfigured
    unless sentence-transformers is installed (see rerank_cross_encoder)."""
    qtoks = set(tokenize(query))
    out = []
    for i, c in enumerate(chunks):
        toks = set(tokenize(c.get("text", "")))
        overlap = len(qtoks & toks) / max(len(qtoks), 1)
        position = 1.0 / (i + 1)
        out.append({**c, "score": float(c.get("score", 0) * 0.5 + overlap * 0.4 + position * 0.1)})
    out.sort(key=lambda x: x["score"], reverse=True)
    return out


def rerank_cross_encoder(query: str, chunks: list[dict]):
    try:
        import sentence_transformers  # noqa: F401
    except ImportError as e:
        from app.services.providers import ProviderNotConfigured
        raise ProviderNotConfigured("Cross-encoder reranking requires sentence-transformers, which is not installed") from e
    raise NotImplementedError("Cross-encoder reranking not wired in this build")


def compress_context(chunks: list[dict], max_context_chars: int = 8000) -> list[dict]:
    total = 0
    out = []
    for c in chunks:
        t = c.get("text", "")
        if total + len(t) > max_context_chars and out:
            break
        out.append(c)
        total += len(t)
    return out


@dataclass
class RetrievalResult:
    chunks: list[dict] = field(default_factory=list)
    scores: list[float] = field(default_factory=list)
    latency_ms: int = 0
    mode: str = "hybrid"


def retrieve(query: str, chunks: list[dict], mode: str = "hybrid", top_k: int = 5,
             threshold: float | None = None, embedding_provider=None, vector_store=None,
             filters: dict | None = None, max_context_chars: int = 8000) -> RetrievalResult:
    started = time.time()
    rewritten = query_rewrite(query)
    results: list[dict] = []
    if mode in ("bm25", "hybrid"):
        bm25 = BM25(chunks).score(rewritten)[: max(top_k * 2, 10)]
        bm25_items = [{**d, "score": float(s), "chunk_id": d.get("id") or d.get("chunk_id")} for s, d in bm25 if s > 0]
        if mode == "bm25":
            results = bm25_items
    if mode in ("dense", "hybrid") and vector_store is not None and embedding_provider is not None:
        qemb = embedding_provider.embed([rewritten])[0]
        dense = vector_store.search(qemb, top_k=max(top_k * 2, 10), filters=filters)
        if mode == "dense":
            results = dense
        else:
            results = rrf_fuse([bm25_items, dense])
    if mode == "hybrid" and (vector_store is None or embedding_provider is None):
        results = bm25_items  # dense unavailable: honest BM25-only hybrid fallback
    results = deduplicate(results)
    results = rerank_local(rewritten, results)
    if threshold is not None:
        results = [r for r in results if r.get("score", 0) >= threshold]
    results = compress_context(results[:top_k], max_context_chars)
    latency_ms = int((time.time() - started) * 1000)
    try:
        from app.services import telemetry
        # Safe metadata only: mode/top_k/latency/count — never the query text.
        telemetry.record_retrieval(mode, top_k, latency_ms, len(results))
    except Exception:
        pass
    return RetrievalResult(chunks=results, scores=[r.get("score", 0) for r in results],
                           latency_ms=latency_ms, mode=mode)


def playground_compare(query: str, chunks: list[dict], top_k: int = 5,
                       embedding_provider=None, vector_store=None) -> dict:
    return {mode: retrieve(query, chunks, mode=mode, top_k=top_k,
                           embedding_provider=embedding_provider, vector_store=vector_store).chunks
            for mode in ("dense", "bm25", "hybrid")}
