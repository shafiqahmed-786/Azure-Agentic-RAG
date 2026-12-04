"""Analytics router: GET /overview, /timeseries."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import models, schemas
from app.deps import get_current_user, get_db, require_workspace_role_for
from app.services import analytics as analytics_svc

router = APIRouter(prefix="/workspaces/{workspace_id}/analytics", tags=["analytics"])


@router.get("/overview", response_model=schemas.AnalyticsOut)
def overview(workspace_id: str, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    return analytics_svc.overview(db, workspace_id)


@router.get("/dashboard")
def dashboard(workspace_id: str, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    return analytics_svc.dashboard_aggregates(db, workspace_id)


@router.get("/timeseries")
def timeseries(workspace_id: str, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    return analytics_svc.timeseries(db, workspace_id)
