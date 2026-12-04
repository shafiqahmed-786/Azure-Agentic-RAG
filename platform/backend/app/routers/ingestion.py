"""Ingestion jobs router: status / list (workspace-scoped)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.deps import get_current_user, get_db, pagination, require_workspace_role_for

router = APIRouter(prefix="/workspaces/{workspace_id}/ingestion", tags=["ingestion"])


@router.get("", response_model=list[schemas.IngestionJobOut])
def list_jobs(workspace_id: str, user: models.User = Depends(get_current_user),
              db: Session = Depends(get_db), page: dict = Depends(pagination)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    doc_ids = [d.id for d in db.query(models.Document.id).filter_by(workspace_id=workspace_id).all()]
    return db.query(models.IngestionJob).filter(models.IngestionJob.document_id.in_(doc_ids)).offset(page["skip"]).limit(page["limit"]).all()


@router.get("/{job_id}", response_model=schemas.IngestionJobOut)
def get_job(workspace_id: str, job_id: str, user: models.User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    job = db.get(models.IngestionJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    doc = db.get(models.Document, job.document_id)
    if not doc or doc.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    return job
