"""RQ worker jobs: enqueue_ingestion / process_document.
If Redis is unavailable, process_document can run synchronously (documented
fallback, used in tests). Also copied to platform/worker/."""
from __future__ import annotations

import hashlib
import logging
import time
from datetime import datetime, timezone

from app.config import get_settings
from app.database import SessionLocal, create_session_factory
from app.services import chunking, extraction
from app.services.providers import get_embedding_provider
from app.services.vectorstore import InMemoryVectorStore, get_vector_store
from app import models

logger = logging.getLogger(__name__)
# Raw bytes are kept in-memory only for the synchronous fallback path (tests/dev).
_RAW_STORE: dict[str, bytes] = {}


def register_raw(document_id: str, data: bytes) -> None:
    _RAW_STORE[document_id] = data


def redis_available() -> bool:
    try:
        import redis
        return bool(redis.Redis.from_url(get_settings().REDIS_URL).ping())
    except Exception:
        return False


def enqueue_ingestion(document_id: str, raw: bytes | None = None, db=None) -> str:
    """Enqueue via RQ/Redis; falls back to synchronous processing when Redis is down.
    When ``db`` is supplied (request session, e.g. in tests), the synchronous
    fallback uses that session so status/chunks land in the same database."""
    try:
        import redis
        from rq import Queue
        conn = redis.Redis.from_url(get_settings().REDIS_URL)
        conn.ping()
        q = Queue("ingestion", connection=conn)
        job = q.enqueue("app.worker.process_document", document_id)
        return str(job.id)
    except Exception as e:
        logger.warning("Redis unavailable, processing synchronously: %s", e)
        process_document(document_id, raw=raw, db=db)
        return f"sync-{document_id}"


def process_document(document_id: str, raw: bytes | None = None, db_url: str | None = None, db=None) -> dict:
    """extraction -> chunking -> embedding -> vectorstore -> status transitions."""
    own_session = db is None
    if db is None:
        session_factory, _eng = create_session_factory(db_url) if db_url else (SessionLocal, None)
        db = session_factory()
    try:
        doc = db.get(models.Document, document_id)
        if not doc:
            raise ValueError(f"Document not found: {document_id}")
        job = db.query(models.IngestionJob).filter_by(document_id=document_id).order_by(models.IngestionJob.created_at.desc()).first()
        doc.status = "processing"
        if job:
            job.status = "processing"; job.started_at = datetime.now(timezone.utc); job.progress = 10
        db.commit()
        data = raw if raw is not None else _RAW_STORE.get(document_id)
        if data is None:
            # Azure Blob fallback: re-download from the configured storage
            # provider (opaque workspace/document path; no signed URLs).
            try:
                from app.services.storage import get_storage_provider
                data = get_storage_provider().download(doc.workspace_id, document_id, doc.filename)
            except Exception:
                data = None
        if data is None:
            raise ValueError("No file bytes available for ingestion (upload was not retained)")
        t_ingest = time.time()
        try:
            pages = extraction.extract_pages(data, doc.content_type, doc.filename)
            text = "\n\n".join(p.get("text", "") for p in pages)
            page_count = len(pages) or 1
            meta = pages[0].get("metadata", {}) if pages else {}
            if any(p.get("metadata", {}).get("parser_fallback") for p in pages):
                meta = {**meta, "parser_fallback": "local",
                        "note": "Azure Document Intelligence failed; local parser used"}
        except Exception:
            text, page_count, meta = extraction.extract_text(data, doc.content_type, doc.filename)
            pages = [{"text": text, "page_number": 1, "metadata": meta}]
        doc.page_count = page_count
        if job:
            job.progress = 40
        # Chunk per page so citations keep their page numbers (DI/local parsers).
        chunks = []
        for pg in pages:
            for c in chunking.chunk_text(pg.get("text", ""), get_settings().CHUNK_SIZE,
                                         get_settings().CHUNK_OVERLAP,
                                         page_number=pg.get("page_number", 1)):
                chunks.append({**c, "index": len(chunks)})
        emb = get_embedding_provider()
        vectors = emb.embed([c["text"] for c in chunks]) if chunks else []
        db.query(models.Chunk).filter_by(document_id=document_id).delete()
        store = get_vector_store(db)
        store_items = []
        for c, vec in zip(chunks, vectors):
            row = models.Chunk(document_id=document_id, knowledge_base_id=doc.knowledge_base_id,
                               workspace_id=doc.workspace_id, chunk_index=c["index"],
                               page_number=c["page_number"], text=c["text"],
                               embedding=list(vec), token_count=max(1, len(c["text"]) // 4))
            db.add(row); db.flush()
            store_items.append({"id": row.id, "chunk_id": row.id, "document_id": document_id,
                                "knowledge_base_id": doc.knowledge_base_id,
                                "workspace_id": doc.workspace_id, "text": c["text"],
                                "embedding": list(vec), "page_number": c["page_number"]})
        try:
            store.add_chunks(store_items)
        except Exception:
            pass  # Postgres store persists via Chunk rows already
        db.add(models.DocumentVersion(document_id=document_id, version=doc.version,
                                      checksum=hashlib.sha256(data).hexdigest()))
        doc.status = "indexed"
        if job:
            job.status = "completed"; job.progress = 100; job.finished_at = datetime.now(timezone.utc)
        db.commit()
        _RAW_STORE.pop(document_id, None)
        try:
            from app.services import telemetry
            telemetry.record_ingestion(document_id, len(chunks),
                                       int((time.time() - t_ingest) * 1000), "indexed")
        except Exception:
            pass
        return {"document_id": document_id, "chunks": len(chunks), "status": "indexed"}
    except Exception as e:
        db.rollback()
        doc = db.get(models.Document, document_id)
        if doc:
            doc.status = "failed"; doc.error_message = str(e)
        job = db.query(models.IngestionJob).filter_by(document_id=document_id).order_by(models.IngestionJob.created_at.desc()).first()
        if job:
            job.status = "failed"; job.error_message = str(e); job.finished_at = datetime.now(timezone.utc)
        db.commit()
        logger.exception("Ingestion failed for %s", document_id)
        return {"document_id": document_id, "chunks": 0, "status": "failed", "error": str(e)}
    finally:
        if own_session:
            db.close()
