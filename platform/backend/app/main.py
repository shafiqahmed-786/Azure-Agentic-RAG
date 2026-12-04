"""FastAPI app: Agentic RAG Studio 2.0.0. Mounts /api/v1 routers + legacy shims."""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sse_starlette.sse import EventSourceResponse

from app import schemas
from app.agents.graph import run_graph
from app.config import get_settings
from app.database import Base, SessionLocal, engine
import app.models  # noqa: F401  (registers tables on Base.metadata)
from app.routers import (agent_runs, analytics, auth, chat, documents, evaluations,
                         ingestion, knowledge_bases, providers, retrieval, users, workspaces)
from app.services.providers import ProviderNotConfigured, get_chat_provider

structlog.configure(processors=[structlog.processors.TimeStamper(fmt="iso"),
                                structlog.processors.JSONRenderer()])
log = structlog.get_logger()
settings = get_settings()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fresh DBs (no Alembic run yet) have no tables; create them idempotently.
    Base.metadata.create_all(bind=engine)
    log.info("startup_tables_created")
    yield


app = FastAPI(title="Agentic RAG Studio", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
try:
    from app.services import telemetry as _telemetry
    from app.services.telemetry import CorrelationIdMiddleware
    app.add_middleware(CorrelationIdMiddleware)
    _telemetry.setup_telemetry(app)
except Exception:
    pass  # telemetry is optional; the app must start without it


@app.middleware("http")
async def _log_requests(request: Request, call_next):
    t0 = time.time()
    resp = await call_next(request)
    log.info("request", method=request.method, path=request.url.path,
             status=resp.status_code, latency_ms=int((time.time() - t0) * 1000))
    return resp


for r in (auth.router, users.router, workspaces.router, knowledge_bases.router, documents.router,
          ingestion.router, chat.router, agent_runs.router, retrieval.router, evaluations.router,
          analytics.router, providers.router):
    app.include_router(r, prefix="/api/v1")


@app.get("/health")
def health():
    db_status = "ok"
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:
        db_status = "unavailable"
    redis_status = "unavailable"
    try:
        import redis
        if redis.Redis.from_url(settings.REDIS_URL).ping():
            redis_status = "ok"
    except Exception:
        redis_status = "unavailable"
    return {"status": "ok", "provider": settings.LLM_PROVIDER, "database": db_status, "redis": redis_status}


@app.get("/")
def root():
    return {"name": "Agentic RAG Studio", "version": "2.0.0", "docs": "/docs"}


# --- Legacy shims (deprecated; upstream /invoke /batch /stream) -------------
def _legacy_guard():
    try:
        get_chat_provider()
    except ProviderNotConfigured as e:
        raise HTTPException(status_code=503, detail=f"No LLM provider configured: {e}")


@app.post("/invoke")
def legacy_invoke(payload: schemas.LegacyInvokeRequest):
    _legacy_guard()
    state = run_graph({"query": payload.query, "workspace_id": payload.workspace_id or "",
                       "knowledge_base_id": payload.knowledge_base_id, "messages": []})
    return {"answer": state.get("final_answer", ""), "trace_id": state.get("trace_id"),
            "citations": state.get("citations", []), "agent_trace": state.get("agent_trace", [])}


@app.post("/batch")
def legacy_batch(payloads: list[schemas.LegacyInvokeRequest]):
    _legacy_guard()
    return [legacy_invoke(p) for p in payloads]


@app.post("/stream")
def legacy_stream(payload: schemas.LegacyInvokeRequest):
    _legacy_guard()
    state = run_graph({"query": payload.query, "workspace_id": payload.workspace_id or "",
                       "knowledge_base_id": payload.knowledge_base_id, "messages": []})

    async def events():
        import json
        yield {"event": "token", "data": json.dumps({"token": state.get("final_answer", "")})}
        yield {"event": "done", "data": json.dumps({"trace_id": state.get("trace_id")})}

    return EventSourceResponse(events())
