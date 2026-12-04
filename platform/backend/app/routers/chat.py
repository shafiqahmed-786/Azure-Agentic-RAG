"""Chat router: POST /chat, POST /chat/stream (SSE), conversations CRUD, feedback."""
from __future__ import annotations

import json
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app import models, schemas
from app.agents.graph import run_graph
from app.deps import get_current_user, get_db, pagination, require_workspace_role_for

router = APIRouter(prefix="/workspaces/{workspace_id}/chat", tags=["chat"])


def _content_safety_check(message: str) -> None:
    """Optional pre-check: runs ONLY when CONTENT_SAFETY_ENABLED=true and the
    service is configured (default off — mock/local chat is never blocked)."""
    from app.services import content_safety
    if not content_safety.is_enabled():
        return
    result = content_safety.analyze_text(message)
    if result.get("flagged"):
        raise HTTPException(status_code=400, detail="Message flagged by content safety check")


def _load_chunks(db: Session, workspace_id: str, kb_id: str | None) -> list[dict]:
    q = db.query(models.Chunk).filter_by(workspace_id=workspace_id)
    if kb_id:
        q = q.filter_by(knowledge_base_id=kb_id)
    return [{"id": c.id, "chunk_id": c.id, "document_id": c.document_id, "text": c.text,
             "page_number": c.page_number, "knowledge_base_id": c.knowledge_base_id} for c in q.all()]


def _persist_runs(db: Session, state: dict, conversation_id: str | None, workspace_id: str) -> list[schemas.AgentRunOut]:
    out = []
    trace_id = state.get("trace_id", str(uuid.uuid4()))
    for entry in state.get("agent_trace", []):
        run = models.AgentRun(conversation_id=conversation_id, workspace_id=workspace_id,
                              trace_id=trace_id, agent_name=entry.get("agent_name", "unknown"),
                              status=entry.get("status", "completed"),
                              input_text=state.get("query", ""), output_text=entry.get("output_text", ""),
                              latency_ms=int(entry.get("latency_ms", 0)))
        db.add(run)
        out.append(schemas.AgentRunOut(agent_name=run.agent_name, status=run.status,
                                       output_text=run.output_text, latency_ms=run.latency_ms, trace_id=trace_id))
    return out


def _get_or_create_conversation(db: Session, req: schemas.ChatRequest, workspace_id: str, user: models.User) -> models.Conversation:
    if req.conversation_id:
        conv = db.get(models.Conversation, req.conversation_id)
        if not conv or conv.workspace_id != workspace_id:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return conv
    conv = models.Conversation(workspace_id=workspace_id, user_id=user.id,
                               knowledge_base_id=req.knowledge_base_id,
                               title=req.message[:80])
    db.add(conv); db.flush()
    return conv


@router.post("", response_model=schemas.ChatResponse)
def chat(workspace_id: str, req: schemas.ChatRequest, user: models.User = Depends(get_current_user),
         db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "member")
    _content_safety_check(req.message)
    if req.knowledge_base_id:
        kb = db.get(models.KnowledgeBase, req.knowledge_base_id)
        if not kb or kb.workspace_id != workspace_id:
            raise HTTPException(status_code=404, detail="Knowledge base not found")
    t0 = time.time()
    conv = _get_or_create_conversation(db, req, workspace_id, user)
    db.add(models.Message(conversation_id=conv.id, role="user", content=req.message))
    chunks = _load_chunks(db, workspace_id, req.knowledge_base_id)
    state = run_graph({"query": req.message, "workspace_id": workspace_id,
                       "knowledge_base_id": req.knowledge_base_id, "messages": [{"role": "user", "content": req.message}]},
                      chunks=chunks, db=db)
    latency = int((time.time() - t0) * 1000)
    citations = [schemas.CitationOut(**{k: c.get(k) for k in ("chunk_id", "document_id", "text", "score", "page_number") if k in c})
                 for c in state.get("citations", [])]
    # document_name for citations, when available
    for cit, raw in zip(citations, state.get("citations", [])):
        if raw.get("document_id"):
            doc = db.get(models.Document, raw["document_id"])
            cit.document_name = doc.filename if doc else None
    runs = _persist_runs(db, state, conv.id, workspace_id)
    db.add(models.Message(conversation_id=conv.id, role="assistant", content=state.get("final_answer", ""),
                          citations=[c.model_dump() for c in citations]))
    db.commit()
    return schemas.ChatResponse(answer=state.get("final_answer", ""), citations=citations, agent_runs=runs,
                                trace_id=state.get("trace_id", ""), latency_ms=latency, conversation_id=conv.id)


@router.post("/stream")
def chat_stream(workspace_id: str, req: schemas.ChatRequest, user: models.User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "member")
    _content_safety_check(req.message)
    t0 = time.time()
    conv = _get_or_create_conversation(db, req, workspace_id, user)
    db.add(models.Message(conversation_id=conv.id, role="user", content=req.message))
    chunks = _load_chunks(db, workspace_id, req.knowledge_base_id)
    state = run_graph({"query": req.message, "workspace_id": workspace_id,
                       "knowledge_base_id": req.knowledge_base_id, "messages": [{"role": "user", "content": req.message}]},
                      chunks=chunks, db=db)
    latency = int((time.time() - t0) * 1000)
    runs = _persist_runs(db, state, conv.id, workspace_id)
    db.add(models.Message(conversation_id=conv.id, role="assistant", content=state.get("final_answer", ""),
                          citations=state.get("citations", [])))
    db.commit()
    answer = state.get("final_answer", "")

    async def events():
        for entry in state.get("agent_trace", []):
            yield {"event": "agent_start", "data": json.dumps({"agent": entry.get("agent_name")})}
            yield {"event": "agent_end", "data": json.dumps({"agent": entry.get("agent_name"), "status": entry.get("status")})}
        yield {"event": "token", "data": json.dumps({"token": answer})}
        for c in state.get("citations", []):
            yield {"event": "citation", "data": json.dumps(c)}
        yield {"event": "done", "data": json.dumps({"trace_id": state.get("trace_id"), "latency_ms": latency,
                                                    "conversation_id": conv.id})}

    return EventSourceResponse(events())


@router.get("/conversations", response_model=list[schemas.ConversationOut])
def list_conversations(workspace_id: str, user: models.User = Depends(get_current_user),
                       db: Session = Depends(get_db), page: dict = Depends(pagination)):
    require_workspace_role_for(workspace_id, user, db, "viewer")
    return db.query(models.Conversation).filter_by(workspace_id=workspace_id).offset(page["skip"]).limit(page["limit"]).all()


@router.patch("/conversations/{conversation_id}", response_model=schemas.ConversationOut)
def rename_conversation(workspace_id: str, conversation_id: str, payload: schemas.ConversationRename,
                        user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "member")
    conv = db.get(models.Conversation, conversation_id)
    if not conv or conv.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conv.title = payload.title; db.commit(); db.refresh(conv)
    return conv


@router.delete("/conversations/{conversation_id}")
def delete_conversation(workspace_id: str, conversation_id: str, user: models.User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "member")
    conv = db.get(models.Conversation, conversation_id)
    if not conv or conv.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    db.delete(conv); db.commit()
    return {"detail": "Conversation deleted"}


@router.post("/messages/{message_id}/feedback", status_code=201)
def give_feedback(workspace_id: str, message_id: str, payload: schemas.FeedbackCreate,
                  user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace_role_for(workspace_id, user, db, "member")
    msg = db.get(models.Message, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    fb = models.Feedback(message_id=message_id, user_id=user.id, rating=payload.rating, comment=payload.comment)
    db.add(fb)
    msg.feedback = payload.rating
    db.commit()
    return {"detail": "Feedback recorded"}
