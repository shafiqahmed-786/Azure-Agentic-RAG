"""Evaluations router: datasets/questions CRUD, run eval (deterministic metrics), results."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.agents.graph import run_graph
from app.deps import get_current_user, get_db, pagination, require_workspace_role_for
from app.services.evaluation import compute_metrics, estimate_cost_usd, estimate_tokens

router = APIRouter(prefix="/workspaces/{workspace_id}/evaluations", tags=["evaluations"])


@router.post("/datasets", response_model=schemas.EvalDatasetOut, status_code=201)
def create_dataset(workspace_id: str, payload: schemas.EvalDatasetCreate, user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "member")
    ds = models.EvalDataset(workspace_id=workspace_id, name=payload.name)
    db.add(ds); db.commit(); db.refresh(ds)
    return ds


@router.get("/datasets", response_model=list[schemas.EvalDatasetOut])
def list_datasets(workspace_id: str, user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db), page: dict = Depends(pagination)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    return db.query(models.EvalDataset).filter_by(workspace_id=workspace_id).offset(page["skip"]).limit(page["limit"]).all()


@router.post("/datasets/{dataset_id}/questions", response_model=schemas.EvalQuestionOut, status_code=201)
def add_question(workspace_id: str, dataset_id: str, payload: schemas.EvalQuestionCreate,
                 user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "member")
    ds = db.get(models.EvalDataset, dataset_id)
    if not ds or ds.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Dataset not found")
    q = models.EvalQuestion(dataset_id=dataset_id, question=payload.question,
                            reference_answer=payload.reference_answer, expected_sources=payload.expected_sources)
    db.add(q); db.commit(); db.refresh(q)
    return q


@router.get("/datasets/{dataset_id}/questions", response_model=list[schemas.EvalQuestionOut])
def list_questions(workspace_id: str, dataset_id: str, user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db), page: dict = Depends(pagination)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    return db.query(models.EvalQuestion).filter_by(dataset_id=dataset_id).offset(page["skip"]).limit(page["limit"]).all()


@router.post("/runs", response_model=schemas.EvalRunOut, status_code=201)
def run_eval(workspace_id: str, payload: schemas.EvalRunCreate, user: models.User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "member")
    ds = db.get(models.EvalDataset, payload.dataset_id)
    if not ds or ds.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Dataset not found")
    run = models.EvalRun(dataset_id=payload.dataset_id, config=payload.config, status="running")
    db.add(run); db.flush()
    questions = db.query(models.EvalQuestion).filter_by(dataset_id=payload.dataset_id).all()
    chunks = [{"id": c.id, "chunk_id": c.id, "document_id": c.document_id, "text": c.text,
               "page_number": c.page_number} for c in db.query(models.Chunk).filter_by(workspace_id=workspace_id).all()]
    for q in questions:
        t0 = time.time()
        state = run_graph({"query": q.question, "workspace_id": workspace_id, "messages": []}, chunks=chunks, db=db)
        answer = state.get("final_answer", "")
        context = " ".join(c.get("text", "") for c in state.get("retrieved_chunks", []))
        ctx_ids = [c.get("chunk_id") or c.get("id") for c in state.get("retrieved_chunks", [])]
        cited = [c.get("chunk_id") for c in state.get("citations", []) if c.get("chunk_id")]
        m = compute_metrics(q.question, answer, context, q.reference_answer, cited_ids=cited, context_ids=ctx_ids)
        latency = int((time.time() - t0) * 1000)
        tokens = estimate_tokens(q.question) + estimate_tokens(answer)
        db.add(models.EvalResult(eval_run_id=run.id, question_id=q.id, answer=answer,
                                 faithfulness=m["faithfulness"], answer_relevancy=m["answer_relevancy"],
                                 context_precision=m["context_precision"], context_recall=m["context_recall"],
                                 citation_coverage=m["citation_coverage"], latency_ms=latency, tokens_used=tokens))
    run.status = "completed"
    run.config = {**payload.config, "method": compute_metrics("", "", "")["method"],
                  "cost_estimate_usd": "see per-result tokens; estimate via settings rates"}
    db.commit(); db.refresh(run)
    return run


@router.get("/runs", response_model=list[schemas.EvalRunOut])
def list_runs(workspace_id: str, user: models.User = Depends(get_current_user),
              db: Session = Depends(get_db), page: dict = Depends(pagination)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    ds_ids = [d.id for d in db.query(models.EvalDataset.id).filter_by(workspace_id=workspace_id).all()]
    return db.query(models.EvalRun).filter(models.EvalRun.dataset_id.in_(ds_ids)).offset(page["skip"]).limit(page["limit"]).all()


@router.get("/runs/{run_id}/results", response_model=list[schemas.EvalResultOut])
def list_results(workspace_id: str, run_id: str, user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db), page: dict = Depends(pagination)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    run = db.get(models.EvalRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Eval run not found")
    return db.query(models.EvalResult).filter_by(eval_run_id=run_id).offset(page["skip"]).limit(page["limit"]).all()
