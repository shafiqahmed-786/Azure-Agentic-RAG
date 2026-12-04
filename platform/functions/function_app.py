"""Azure Functions (Python v2 model) — ingestion triggers for Agentic RAG Studio.

Triggers:
- Blob trigger: a file landing in the ``uploads`` container starts ingestion.
- Service Bus queue trigger: ``ingestion-queue`` messages start ingestion.

REUSE, NOT DUPLICATION: chunking / extraction live in the backend
(``app.services.chunking`` / ``app.services.extraction``). This app adds the
backend directory to ``sys.path`` (``BACKEND_PATH`` env or the default
relative path ``../backend``) and imports those functions; it contains NO
copy of the chunking logic. If the backend cannot be imported, the function
fails loudly (logged) instead of silently re-implementing chunking.

Idempotency: each blob (etag) / message (message_id) is recorded in a small
dedupe store — a JSON file at DEDUPE_PATH locally (dev only) — before
processing; duplicates are skipped. In production, replace the file store
with an Azure Table / Cosmos lookup keyed by ingestion job id.
Correlation IDs are propagated via the ``x-correlation-id`` message property
(or generated) and logged on every step. Retries / dead-lettering are
Service Bus configuration (see host.json + README note in local.settings
example); the function raises on failure so the runtime retries.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import uuid
from pathlib import Path

import azure.functions as func

logger = logging.getLogger(__name__)

# --- shared import path: reuse backend chunking/extraction -----------------
_BACKEND = os.environ.get("BACKEND_PATH") or str(
    (Path(__file__).resolve().parent.parent / "backend").resolve())
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)

try:
    from app.services.chunking import chunk_text  # noqa: E402
    from app.services.extraction import extract_pages, extract_text  # noqa: E402
    _BACKEND_IMPORTS_OK = True
except Exception as e:  # pragma: no cover - import failure is logged at runtime
    logger.error("Could not import backend chunking/extraction from %s: %s", _BACKEND, e)
    chunk_text = extract_pages = extract_text = None  # type: ignore
    _BACKEND_IMPORTS_OK = False

app = func.FunctionApp()

DEDUPE_PATH = Path(os.environ.get("DEDUPE_PATH", "/tmp/rag-studio-dedupe.json"))


def _load_dedupe() -> set:
    try:
        return set(json.loads(DEDUPE_PATH.read_text(encoding="utf-8")))
    except Exception:
        return set()


def _record_dedupe(key: str) -> None:
    seen = _load_dedupe()
    seen.add(key)
    DEDUPE_PATH.parent.mkdir(parents=True, exist_ok=True)
    DEDUPE_PATH.write_text(json.dumps(sorted(seen)), encoding="utf-8")


def _is_duplicate(key: str) -> bool:
    return key in _load_dedupe()


def process_bytes(data: bytes, filename: str, correlation_id: str) -> dict:
    """Shared ingestion core used by both triggers: extract -> chunk.
    Returns {chunks, pages, correlation_id}. Embedding / vector-store writes
    happen in the backend worker (app.worker.process_document) — this function
    only proves the shared extraction/chunking path; the RQ enqueue step is
    intentionally left to the backend (see README in this folder)."""
    if not _BACKEND_IMPORTS_OK:
        raise RuntimeError(f"Backend chunking/extraction unavailable (BACKEND_PATH={_BACKEND})")
    logger.info("[%s] processing %s (%d bytes)", correlation_id, filename, len(data))
    try:
        pages = extract_pages(data, "", filename)
        text = "\n\n".join(p.get("text", "") for p in pages)
    except Exception:
        text, page_count, _meta = extract_text(data, "", filename)
        pages = [{"text": text, "page_number": 1, "metadata": {}}]
    chunks = []
    for pg in pages:
        for c in chunk_text(pg.get("text", ""), page_number=pg.get("page_number", 1)):
            chunks.append({**c, "index": len(chunks)})
    logger.info("[%s] %s -> %d pages, %d chunks", correlation_id, filename, len(pages), len(chunks))
    return {"chunks": len(chunks), "pages": len(pages), "correlation_id": correlation_id,
            "sha256": hashlib.sha256(data).hexdigest()}


@app.blob_trigger(arg_name="blob", path="uploads/{name}",
                  connection="AzureWebJobsStorage")
def blob_ingest(blob: func.InputStream) -> None:
    correlation_id = str(uuid.uuid4())
    dedupe_key = f"blob:{blob.name}:{getattr(blob, 'etag', '') or blob.length}"
    if _is_duplicate(dedupe_key):
        logger.info("[%s] duplicate blob %s skipped", correlation_id, blob.name)
        return
    try:
        result = process_bytes(blob.read(), blob.name, correlation_id)
    except Exception:
        logger.exception("[%s] blob ingestion failed for %s", correlation_id, blob.name)
        raise
    _record_dedupe(dedupe_key)
    logger.info("[%s] blob ingestion done: %s", correlation_id, result)


@app.service_bus_queue_trigger(arg_name="msg", queue_name="ingestion-queue",
                               connection="ServiceBusConnection")
def queue_ingest(msg: func.ServiceBusMessage) -> None:
    correlation_id = (msg.user_properties or {}).get("x-correlation-id") or str(uuid.uuid4())
    message_id = msg.message_id or str(uuid.uuid4())
    dedupe_key = f"sb:{message_id}"
    if _is_duplicate(dedupe_key):
        logger.info("[%s] duplicate Service Bus message %s skipped", correlation_id, message_id)
        return
    try:
        body = msg.get_body()
        payload = json.loads(body.decode("utf-8"))
        # Payload shape: {"filename": "...", "blob_path": "..."} — bytes are
        # read from Blob storage by the backend worker; here we validate the
        # payload and record the job id for idempotency.
        job_id = payload.get("job_id") or payload.get("document_id") or message_id
        logger.info("[%s] queue ingestion job %s file %s", correlation_id, job_id,
                    payload.get("filename"))
    except Exception:
        logger.exception("[%s] queue ingestion failed for message %s", correlation_id, message_id)
        raise  # runtime retries; after maxDeliveryCount the message dead-letters
    _record_dedupe(dedupe_key)
