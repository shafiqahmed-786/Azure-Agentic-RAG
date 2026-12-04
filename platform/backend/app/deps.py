"""FastAPI dependencies: DB session, current user, workspace RBAC, pagination."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import models
from app.database import SessionLocal
from app.security import decode_token

ROLE_RANK = {"viewer": 1, "member": 2, "admin": 3, "owner": 4}
bearer = HTTPBearer(auto_error=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> models.User:
    if creds is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = decode_token(creds.credentials)
        if payload.get("type") != "access":
            raise HTTPException(status_code=401, detail="Invalid token type")
        user_id = payload.get("sub")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = db.get(models.User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    return user


def get_workspace_or_404(db: Session, workspace_id: str) -> models.Workspace:
    ws = db.get(models.Workspace, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws


def get_membership(db: Session, workspace_id: str, user_id: str) -> models.WorkspaceMembership | None:
    return db.query(models.WorkspaceMembership).filter_by(workspace_id=workspace_id, user_id=user_id).first()


def require_workspace_role(workspace_id: str, min_role: str = "viewer"):
    """Dependency factory enforcing membership + role hierarchy owner>admin>member>viewer."""
    def _check(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
        ws = get_workspace_or_404(db, workspace_id)
        if user.is_superuser:
            return ws
        m = get_membership(db, workspace_id, user.id)
        if not m or ROLE_RANK.get(m.role, 0) < ROLE_RANK[min_role]:
            raise HTTPException(status_code=403, detail="Insufficient workspace role")
        return ws
    return _check


def require_workspace_member(workspace_id: str, user: models.User, db: Session) -> models.Workspace:
    """Imperative version (workspace_id comes from body/path, not a fixed string)."""
    ws = get_workspace_or_404(db, workspace_id)
    if user.is_superuser:
        return ws
    if not get_membership(db, workspace_id, user.id):
        raise HTTPException(status_code=403, detail="Not a workspace member")
    return ws


def require_workspace_role_for(workspace_id: str, user: models.User, db: Session, min_role: str) -> models.Workspace:
    ws = get_workspace_or_404(db, workspace_id)
    if user.is_superuser:
        return ws
    m = get_membership(db, workspace_id, user.id)
    if not m or ROLE_RANK.get(m.role, 0) < ROLE_RANK[min_role]:
        raise HTTPException(status_code=403, detail="Insufficient workspace role")
    return ws


def pagination(skip: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    return {"skip": skip, "limit": limit}
