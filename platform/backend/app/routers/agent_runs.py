"""Agent runs router: list / get by trace_id (workspace-scoped)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models
from app.deps import get_current_user, get_db, pagination, require_workspace_role_for

router = APIRouter(prefix="/workspaces/{workspace_id}/agent-runs", tags=["agent-runs"])


@router.get("")
def list_runs(workspace_id: str, user: models.User = Depends(get_current_user),
              db: Session = Depends(get_db), page: dict = Depends(pagination)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    rows = db.query(models.AgentRun).filter_by(workspace_id=workspace_id).offset(page["skip"]).limit(page["limit"]).all()
    return [{"id": r.id, "trace_id": r.trace_id, "agent_name": r.agent_name, "status": r.status,
             "output_text": r.output_text, "latency_ms": r.latency_ms, "tokens_used": r.tokens_used,
             "conversation_id": r.conversation_id} for r in rows]


@router.get("/trace/{trace_id}")
def get_by_trace(workspace_id: str, trace_id: str, user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    rows = db.query(models.AgentRun).filter_by(workspace_id=workspace_id, trace_id=trace_id).all()
    if not rows:
        raise HTTPException(status_code=404, detail="Trace not found")
    return [{"id": r.id, "trace_id": r.trace_id, "agent_name": r.agent_name, "status": r.status,
             "output_text": r.output_text, "latency_ms": r.latency_ms} for r in rows]
