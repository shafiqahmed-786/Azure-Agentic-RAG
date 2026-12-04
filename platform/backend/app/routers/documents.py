"""Documents router: upload (multipart), list, get, delete, reindex."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app import models, schemas
from app.config import get_settings
from app.deps import get_current_user, get_db, pagination, require_workspace_role_for
from app.services.extraction import extract_text, sanitize_filename
from app.worker import enqueue_ingestion, register_raw

router = APIRouter(prefix="/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents", tags=["documents"])


def _check_kb(db, workspace_id, kb_id, user, min_role):
    require_workspace_role_for(workspace_id, user, db, min_role)
    kb = db.get(models.KnowledgeBase, kb_id)
    if not kb or kb.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return kb


@router.post("", response_model=schemas.DocumentOut, status_code=201)
async def upload_document(workspace_id: str, kb_id: str, file: UploadFile = File(...),
                          user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    _check_kb(db, workspace_id, kb_id, user, "member")
    data = await file.read()
    settings = get_settings()
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds MAX_UPLOAD_MB={settings.MAX_UPLOAD_MB}")
    try:
        extract_text(data, file.content_type or "", file.filename or "upload.txt")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    doc = models.Document(knowledge_base_id=kb_id, workspace_id=workspace_id,
                          filename=sanitize_filename(file.filename or "upload.txt"),
                          content_type=file.content_type or "", size_bytes=len(data), status="queued")
    db.add(doc); db.flush()
    db.add(models.IngestionJob(document_id=doc.id, status="queued"))
    db.commit(); db.refresh(doc)
    # Storage provider: local by default; Azure Blob when STORAGE_PROVIDER=azure_blob.
    # The returned record holds an opaque id/path only — never a signed URL.
    try:
        from app.services.storage import get_storage_provider
        get_storage_provider().upload(workspace_id, doc.id, doc.filename, data,
                                      file.content_type or "")
    except Exception:
        pass  # local in-memory fallback below still lets ingestion proceed
    register_raw(doc.id, data)
    enqueue_ingestion(doc.id, raw=data, db=db)  # sync fallback when Redis is down
    db.refresh(doc)
    return doc


@router.get("", response_model=list[schemas.DocumentOut])
def list_documents(workspace_id: str, kb_id: str, user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db), page: dict = Depends(pagination)):
    _check_kb(db, workspace_id, kb_id, user, "viewer")
    return db.query(models.Document).filter_by(knowledge_base_id=kb_id).offset(page["skip"]).limit(page["limit"]).all()


@router.get("/{document_id}", response_model=schemas.DocumentOut)
def get_document(workspace_id: str, kb_id: str, document_id: str, user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    _check_kb(db, workspace_id, kb_id, user, "viewer")
    doc = db.get(models.Document, document_id)
    if not doc or doc.knowledge_base_id != kb_id:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


@router.delete("/{document_id}")
def delete_document(workspace_id: str, kb_id: str, document_id: str, user: models.User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    _check_kb(db, workspace_id, kb_id, user, "member")
    doc = db.get(models.Document, document_id)
    if not doc or doc.knowledge_base_id != kb_id:
        raise HTTPException(status_code=404, detail="Document not found")
    db.query(models.Chunk).filter_by(document_id=document_id).delete()
    db.delete(doc); db.commit()
    return {"detail": "Document deleted"}


@router.post("/{document_id}/reindex", response_model=schemas.IngestionJobOut)
def reindex(workspace_id: str, kb_id: str, document_id: str, user: models.User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    _check_kb(db, workspace_id, kb_id, user, "member")
    doc = db.get(models.Document, document_id)
    if not doc or doc.knowledge_base_id != kb_id:
        raise HTTPException(status_code=404, detail="Document not found")
    job = models.IngestionJob(document_id=document_id, status="queued")
    db.add(job); db.commit(); db.refresh(job)
    return job
