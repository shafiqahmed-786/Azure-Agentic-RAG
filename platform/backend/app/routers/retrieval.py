"""Retrieval router: POST /search, POST /playground/compare."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import models, schemas
from app.deps import get_current_user, get_db, require_workspace_role_for
from app.services.providers import get_embedding_provider
from app.services.retrieval import playground_compare, retrieve
from app.services.vectorstore import InMemoryVectorStore

router = APIRouter(prefix="/workspaces/{workspace_id}/retrieval", tags=["retrieval"])


def _chunks(db: Session, workspace_id: str, kb_id: str | None) -> list[dict]:
    q = db.query(models.Chunk).filter_by(workspace_id=workspace_id)
    if kb_id:
        q = q.filter_by(knowledge_base_id=kb_id)
    rows = q.all()
    emb = get_embedding_provider()
    vs = InMemoryVectorStore()
    items = []
    for c in rows:
        item = {"id": c.id, "chunk_id": c.id, "document_id": c.document_id, "text": c.text,
                "page_number": c.page_number, "knowledge_base_id": c.knowledge_base_id,
                "embedding": c.embedding}
        items.append(item)
    vs.add_chunks(items)
    return items, vs, emb


@router.post("/search", response_model=schemas.RetrievalResponse)
def search(workspace_id: str, req: schemas.RetrievalRequest, user: models.User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    items, vs, emb = _chunks(db, workspace_id, req.knowledge_base_id)
    result = retrieve(req.query, items, mode=req.mode, top_k=req.top_k, threshold=req.threshold,
                      embedding_provider=emb, vector_store=vs)
    return schemas.RetrievalResponse(
        chunks=[schemas.RetrievalChunkOut(chunk_id=c.get("chunk_id") or c.get("id") or "",
                                          document_id=c.get("document_id"), text=c.get("text", ""),
                                          score=float(c.get("score", 0)), page_number=c.get("page_number"))
                for c in result.chunks],
        mode=result.mode, latency_ms=result.latency_ms)


@router.post("/playground/compare")
def compare(workspace_id: str, req: schemas.RetrievalRequest, user: models.User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    items, vs, emb = _chunks(db, workspace_id, req.knowledge_base_id)
    out = playground_compare(req.query, items, top_k=req.top_k, embedding_provider=emb, vector_store=vs)
    return {mode: [{"chunk_id": c.get("chunk_id") or c.get("id") or "", "text": c.get("text", ""),
                    "score": float(c.get("score", 0))} for c in chunks] for mode, chunks in out.items()}
