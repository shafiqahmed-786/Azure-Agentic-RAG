"""Knowledge bases router: CRUD (workspace-scoped)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.deps import get_current_user, get_db, pagination, require_workspace_role_for

router = APIRouter(prefix="/workspaces/{workspace_id}/knowledge-bases", tags=["knowledge-bases"])


@router.post("", response_model=schemas.KBOut, status_code=201)
def create_kb(workspace_id: str, payload: schemas.KBCreate, user: models.User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "member")
    kb = models.KnowledgeBase(workspace_id=workspace_id, name=payload.name,
                              description=payload.description, retrieval_config=payload.retrieval_config)
    db.add(kb); db.commit(); db.refresh(kb)
    return kb


@router.get("", response_model=list[schemas.KBOut])
def list_kbs(workspace_id: str, user: models.User = Depends(get_current_user), db: Session = Depends(get_db),
             page: dict = Depends(pagination)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    return db.query(models.KnowledgeBase).filter_by(workspace_id=workspace_id).offset(page["skip"]).limit(page["limit"]).all()


@router.get("/{kb_id}", response_model=schemas.KBOut)
def get_kb(workspace_id: str, kb_id: str, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    kb = db.get(models.KnowledgeBase, kb_id)
    if not kb or kb.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return kb


@router.delete("/{kb_id}")
def delete_kb(workspace_id: str, kb_id: str, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "admin")
    kb = db.get(models.KnowledgeBase, kb_id)
    if not kb or kb.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    db.delete(kb); db.commit()
    return {"detail": "Knowledge base deleted"}
