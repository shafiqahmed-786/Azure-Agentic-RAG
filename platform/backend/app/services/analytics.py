"""Aggregate analytics queries over the models, returning plain dicts."""
from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models


def overview(db: Session, workspace_id: str) -> dict:
    convs = db.query(models.Conversation).filter_by(workspace_id=workspace_id).count()
    msgs = db.query(models.Message).join(models.Conversation).filter(models.Conversation.workspace_id == workspace_id).count()
    docs = db.query(models.Document).filter_by(workspace_id=workspace_id).count()
    runs = db.query(models.AgentRun).filter_by(workspace_id=workspace_id)
    total_runs = runs.count()
    failed = runs.filter_by(status="failed").count()
    avg_lat = db.query(func.avg(models.AgentRun.latency_ms)).filter_by(workspace_id=workspace_id).scalar()
    total_tokens = db.query(func.coalesce(func.sum(models.AgentRun.tokens_used), 0)).filter_by(workspace_id=workspace_id).scalar()
    jobs = db.query(models.IngestionJob).join(models.Document).filter(models.Document.workspace_id == workspace_id)
    ingestion = {
        "total": jobs.count(),
        "completed": jobs.filter(models.IngestionJob.status == "completed").count(),
        "failed": jobs.filter(models.IngestionJob.status == "failed").count(),
    }
    return {
        "counts": {"conversations": convs, "messages": msgs, "documents": docs, "agent_runs": total_runs},
        "avg_latency_ms": float(avg_lat) if avg_lat is not None else None,
        "error_rate": (failed / total_runs) if total_runs else None,
        "total_tokens": int(total_tokens or 0),
        "ingestion": ingestion,
    }


def timeseries(db: Session, workspace_id: str) -> list[dict]:
    rows = (db.query(func.date(models.AgentRun.created_at).label("day"), func.count().label("n"),
                     func.avg(models.AgentRun.latency_ms).label("avg_lat"))
            .filter_by(workspace_id=workspace_id).group_by(func.date(models.AgentRun.created_at))
            .order_by("day").all())
    return [{"day": str(r.day), "runs": int(r.n), "avg_latency_ms": float(r.avg_lat) if r.avg_lat is not None else None} for r in rows]


def dashboard_aggregates(db: Session, workspace_id: str) -> dict:
    """Dashboard data for the frontend: agent / retrieval / token / latency /
    ingestion aggregates (safe counts only, no message bodies)."""
    base = overview(db, workspace_id)
    runs = db.query(models.AgentRun).filter_by(workspace_id=workspace_id)
    by_agent = {}
    for name, status, n in (db.query(models.AgentRun.agent_name, models.AgentRun.status,
                                     func.count()).filter_by(workspace_id=workspace_id)
                            .group_by(models.AgentRun.agent_name, models.AgentRun.status).all()):
        by_agent.setdefault(name, {})[status] = int(n)
    lat = db.query(func.min(models.AgentRun.latency_ms), func.max(models.AgentRun.latency_ms),
                   func.avg(models.AgentRun.latency_ms)).filter_by(workspace_id=workspace_id).first()
    return {**base,
            "agents": {"by_agent_status": by_agent},
            "latency": {"min_ms": int(lat[0]) if lat and lat[0] is not None else None,
                        "max_ms": int(lat[1]) if lat and lat[1] is not None else None,
                        "avg_ms": float(lat[2]) if lat and lat[2] is not None else None},
            "timeseries": timeseries(db, workspace_id)}
