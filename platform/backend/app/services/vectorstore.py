"""Vector stores: InMemory (default, cosine), Postgres pgvector (raw SQL), Azure Search (REST).

Azure AI Search (2024-07-01 API):
- index schema: id (key), document_id, knowledge_base_id, workspace_id, text,
  page_number, embedding (Collection(Edm.Single), dimensions from the embedding
  provider — 1536 for Azure OpenAI text-embedding-3-small default).
- search: keyword + dense + hybrid via ``vectorQueries`` + ``search`` text,
  semantic config when AZURE_SEARCH_SEMANTIC_CONFIG is set, OData ``$filter``
  built ONLY from the server-side ``filters`` arg (workspace_id /
  knowledge_base_id / document_id) — never from client input.
- delete: Azure Search has no delete-by-filter; we search for matching ids
  (filter-scoped, top 1000) and delete by key batch. Documented here.
- VECTOR_STORE env selects the backend: auto|pgvector|azure_search.
"""
from __future__ import annotations

import logging
import math
import time
from abc import ABC, abstractmethod

import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.services.providers import ProviderNotConfigured

logger = logging.getLogger(__name__)


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def build_odata_filter(filters: dict | None) -> str | None:
    """Build a server-side OData filter from the trusted ``filters`` arg only.
    Values are single-quote escaped ('' doubling). Never built from raw
    client query text."""
    if not filters:
        return None
    parts = []
    for field in ("workspace_id", "knowledge_base_id", "document_id"):
        val = filters.get(field)
        if val:
            parts.append(f"{field} eq '{str(val).replace(chr(39), chr(39) * 2)}'")
    return " and ".join(parts) if parts else None


class VectorStore(ABC):
    @abstractmethod
    def add_chunks(self, chunks: list[dict]) -> None: ...
    @abstractmethod
    def search(self, query_embedding: list[float], top_k: int = 5, filters: dict | None = None) -> list[dict]: ...
    @abstractmethod
    def delete_document(self, document_id: str) -> None: ...

    def health_check(self) -> dict:
        return {"configured": True, "reachable": None, "latency_ms": None, "error": None}


class InMemoryVectorStore(VectorStore):
    """Default for sqlite/dev. Real cosine retrieval over stored embeddings."""

    def __init__(self):
        self._items: list[dict] = []

    def add_chunks(self, chunks: list[dict]) -> None:
        for c in chunks:
            if c.get("embedding"):
                self._items.append(c)

    def search(self, query_embedding, top_k=5, filters=None):
        scored = []
        for item in self._items:
            if filters:
                if filters.get("document_id") and item.get("document_id") != filters["document_id"]:
                    continue
                if filters.get("knowledge_base_id") and item.get("knowledge_base_id") != filters["knowledge_base_id"]:
                    continue
            scored.append((cosine(query_embedding, item["embedding"]), item))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [{"chunk_id": it.get("id") or it.get("chunk_id"), "document_id": it.get("document_id"),
                 "text": it.get("text", ""), "score": float(s), "page_number": it.get("page_number")}
                for s, it in scored[:top_k]]

    def delete_document(self, document_id: str) -> None:
        self._items = [i for i in self._items if i.get("document_id") != document_id]


class PostgresPgVectorStore(VectorStore):
    """Uses pgvector cosine operator via raw SQL; no pgvector python dep required."""

    def __init__(self, db: Session):
        self.db = db

    def add_chunks(self, chunks):
        # Embeddings are already persisted on Chunk rows by the ingestion worker;
        # pgvector search reads them. Nothing extra to do here.
        return None

    def search(self, query_embedding, top_k=5, filters=None):
        emb = "[" + ",".join(str(float(v)) for v in query_embedding) + "]"
        where = ""
        params: dict = {"emb": emb, "k": top_k}
        if filters and filters.get("document_id"):
            where = "WHERE document_id = :doc_id"
            params["doc_id"] = filters["document_id"]
        rows = self.db.execute(text(
            f"SELECT id, document_id, text, page_number, 1 - (embedding <=> CAST(:emb AS vector)) AS score "
            f"FROM chunks {where} ORDER BY embedding <=> CAST(:emb AS vector) LIMIT :k"), params).mappings().all()
        return [{"chunk_id": r["id"], "document_id": r["document_id"], "text": r["text"],
                 "score": float(r["score"]), "page_number": r["page_number"]} for r in rows]

    def delete_document(self, document_id: str) -> None:
        self.db.execute(text("DELETE FROM chunks WHERE document_id = :d"), {"d": document_id})


class AzureSearchVectorStore(VectorStore):
    def __init__(self, embedding_dim: int = 1536):
        s = get_settings()
        if not s.AZURE_SEARCH_ENDPOINT or not s.AZURE_SEARCH_KEY or not s.AZURE_SEARCH_INDEX:
            raise ProviderNotConfigured("Azure AI Search not configured: set AZURE_SEARCH_ENDPOINT, AZURE_SEARCH_KEY, AZURE_SEARCH_INDEX")
        self.s = s
        self.embedding_dim = embedding_dim
        self.last_search_body: dict | None = None  # test/debug hook, no secrets

    def _base(self, suffix: str) -> str:
        return (f"{self.s.AZURE_SEARCH_ENDPOINT.rstrip('/')}/{suffix}"
                f"?api-version={self.s.AZURE_SEARCH_API_VERSION}")

    def _headers(self) -> dict:
        return {"api-key": self.s.AZURE_SEARCH_KEY, "Content-Type": "application/json"}

    def index_schema(self) -> dict:
        return {
            "name": self.s.AZURE_SEARCH_INDEX,
            "fields": [
                {"name": "id", "type": "Edm.String", "key": True, "filterable": True},
                {"name": "document_id", "type": "Edm.String", "filterable": True, "facetable": True},
                {"name": "knowledge_base_id", "type": "Edm.String", "filterable": True},
                {"name": "workspace_id", "type": "Edm.String", "filterable": True},
                {"name": "text", "type": "Edm.String", "searchable": True},
                {"name": "page_number", "type": "Edm.Int32", "filterable": True},
                {"name": "embedding", "type": "Collection(Edm.Single)", "searchable": True,
                 "dimensions": self.embedding_dim, "vectorSearchProfile": "default"},
            ],
            "vectorSearch": {
                "algorithms": [{"name": "hnsw", "kind": "hnsw"}],
                "profiles": [{"name": "default", "algorithm": "hnsw"}],
            },
        }

    def create_index(self) -> dict:
        """PUT (create or update) the index. Returns the service response."""
        url = self._base(f"indexes/{self.s.AZURE_SEARCH_INDEX}")
        r = httpx.put(url, headers=self._headers(), json=self.index_schema(), timeout=self.s.SEARCH_TIMEOUT_S)
        r.raise_for_status()
        return r.json()

    def get_index(self) -> dict:
        url = self._base(f"indexes/{self.s.AZURE_SEARCH_INDEX}")
        r = httpx.get(url, headers=self._headers(), timeout=self.s.SEARCH_TIMEOUT_S)
        r.raise_for_status()
        return r.json()

    def add_chunks(self, chunks):
        if not chunks:
            return {"uploaded": 0}
        docs = []
        for c in chunks:
            cid = c.get("id") or c.get("chunk_id") or f"{c.get('document_id')}-{c.get('index', 0)}"
            docs.append({
                "@search.action": "mergeOrUpload",
                "id": str(cid),
                "document_id": c.get("document_id", ""),
                "knowledge_base_id": c.get("knowledge_base_id", ""),
                "workspace_id": c.get("workspace_id", ""),
                "text": c.get("text", ""),
                "page_number": c.get("page_number"),
                "embedding": list(c.get("embedding") or []),
            })
        url = self._base(f"indexes/{self.s.AZURE_SEARCH_INDEX}/docs/index")
        r = httpx.post(url, headers=self._headers(), json={"value": docs}, timeout=self.s.SEARCH_TIMEOUT_S)
        r.raise_for_status()
        return r.json()

    def search(self, query_embedding, top_k=5, filters=None, query_text: str | None = None,
               skip: int = 0, semantic: bool | None = None) -> list[dict]:
        body: dict = {
            "vectorQueries": [{"vector": list(query_embedding), "k": top_k, "fields": "embedding",
                               "kind": "vector", "exhaustive": False}],
            "select": "id,document_id,knowledge_base_id,workspace_id,text,page_number",
            "top": top_k, "skip": skip,
        }
        if query_text:
            body["search"] = query_text
            body["queryType"] = "semantic" if (semantic or self.s.AZURE_SEARCH_SEMANTIC_CONFIG) else "simple"
        else:
            body["search"] = "*"
        if self.s.AZURE_SEARCH_SEMANTIC_CONFIG and (semantic is not False):
            body["semanticConfiguration"] = self.s.AZURE_SEARCH_SEMANTIC_CONFIG
        odata = build_odata_filter(filters)
        if odata:
            body["filter"] = odata
        self.last_search_body = dict(body)
        url = self._base(f"indexes/{self.s.AZURE_SEARCH_INDEX}/docs/search")
        r = httpx.post(url, headers=self._headers(), json=body, timeout=self.s.SEARCH_TIMEOUT_S)
        r.raise_for_status()
        return [{"chunk_id": d.get("id"), "document_id": d.get("document_id"), "text": d.get("text", ""),
                 "score": float(d.get("@search.score", 0)), "page_number": d.get("page_number"),
                 "knowledge_base_id": d.get("knowledge_base_id")}
                for d in r.json().get("value", [])]

    def update_chunk(self, chunk: dict) -> dict:
        return self.add_chunks([chunk])

    def delete_document(self, document_id: str) -> None:
        """No delete-by-filter in Azure Search: search (filter-scoped) for the
        document's chunk ids, then delete by key batch."""
        found = self.search([0.0] * self.embedding_dim, top_k=1000,
                            filters={"document_id": document_id}, query_text=None)
        ids = [d["chunk_id"] for d in found if d.get("chunk_id")]
        if not ids:
            return None
        docs = [{"@search.action": "delete", "id": str(i)} for i in ids]
        url = self._base(f"indexes/{self.s.AZURE_SEARCH_INDEX}/docs/index")
        r = httpx.post(url, headers=self._headers(), json={"value": docs}, timeout=self.s.SEARCH_TIMEOUT_S)
        r.raise_for_status()
        return None

    def health_check(self) -> dict:
        t0 = time.time()
        try:
            self.get_index()
            return {"configured": True, "reachable": True,
                    "latency_ms": int((time.time() - t0) * 1000), "error": None}
        except Exception as e:
            return {"configured": True, "reachable": False,
                    "latency_ms": int((time.time() - t0) * 1000),
                    "error": f"{type(e).__name__}: {str(e)[:200]}"}


def get_vector_store(db: Session | None = None) -> VectorStore:
    """VECTOR_STORE selector: azure_search | pgvector | auto (default).

    auto: Postgres pgvector when DATABASE_URL is postgresql and a session is
    supplied, else InMemory. Explicit ``pgvector`` without a session raises
    ProviderNotConfigured (it needs a DB session)."""
    s = get_settings()
    mode = (s.VECTOR_STORE or "auto").lower()
    if mode == "azure_search":
        dim = 1536
        try:
            from app.services.providers import get_embedding_provider
            dim = get_embedding_provider().dim
        except Exception:
            pass
        return AzureSearchVectorStore(embedding_dim=dim)
    if mode == "pgvector":
        if db is None:
            raise ProviderNotConfigured("VECTOR_STORE=pgvector requires a database session")
        return PostgresPgVectorStore(db)
    if s.DATABASE_URL.startswith("postgresql://") and db is not None:
        return PostgresPgVectorStore(db)
    return InMemoryVectorStore()
