"""Workspaces router: CRUD + members + role changes."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.deps import get_current_user, get_db, pagination, require_workspace_role_for

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"


@router.post("", response_model=schemas.WorkspaceOut, status_code=201)
def create_workspace(payload: schemas.WorkspaceCreate, user: models.User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    slug = payload.slug or _slug(payload.name)
    if db.query(models.Workspace).filter_by(slug=slug).first():
        raise HTTPException(status_code=400, detail="Slug already in use")
    ws = models.Workspace(name=payload.name, slug=slug, owner_id=user.id)
    db.add(ws); db.flush()
    db.add(models.WorkspaceMembership(workspace_id=ws.id, user_id=user.id, role="owner"))
    db.commit(); db.refresh(ws)
    return ws


@router.get("", response_model=list[schemas.WorkspaceOut])
def list_workspaces(user: models.User = Depends(get_current_user), db: Session = Depends(get_db),
                    page: dict = Depends(pagination)):
    if user.is_superuser:
        q = db.query(models.Workspace)
    else:
        q = (db.query(models.Workspace).join(models.WorkspaceMembership)
             .filter(models.WorkspaceMembership.user_id == user.id))
    return q.offset(page["skip"]).limit(page["limit"]).all()


@router.get("/{workspace_id}", response_model=schemas.WorkspaceOut)
def get_workspace(workspace_id: str, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return require_workspace_role_for(workspace_id, user, db, "viewer")


@router.delete("/{workspace_id}")
def delete_workspace(workspace_id: str, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = require_workspace_role_for(workspace_id, user, db, "owner")
    db.delete(ws); db.commit()
    return {"detail": "Workspace deleted"}


@router.get("/{workspace_id}/members", response_model=list[schemas.MembershipOut])
def list_members(workspace_id: str, user: models.User = Depends(get_current_user), db: Session = Depends(get_db),
                 page: dict = Depends(pagination)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    return db.query(models.WorkspaceMembership).filter_by(workspace_id=workspace_id).offset(page["skip"]).limit(page["limit"]).all()


@router.post("/{workspace_id}/members", response_model=schemas.MembershipOut, status_code=201)
def add_member(workspace_id: str, payload: schemas.MemberAdd, user: models.User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "admin")
    target = None
    if payload.user_id:
        target = db.get(models.User, payload.user_id)
    elif payload.email:
        target = db.query(models.User).filter_by(email=payload.email).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if db.query(models.WorkspaceMembership).filter_by(workspace_id=workspace_id, user_id=target.id).first():
        raise HTTPException(status_code=400, detail="Already a member")
    m = models.WorkspaceMembership(workspace_id=workspace_id, user_id=target.id, role=payload.role)
    db.add(m); db.commit(); db.refresh(m)
    return m


@router.patch("/{workspace_id}/members/{user_id}", response_model=schemas.MembershipOut)
def change_role(workspace_id: str, user_id: str, payload: schemas.MemberRoleUpdate,
                user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "admin")
    m = db.query(models.WorkspaceMembership).filter_by(workspace_id=workspace_id, user_id=user_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Membership not found")
    m.role = payload.role; db.commit(); db.refresh(m)
    return m
