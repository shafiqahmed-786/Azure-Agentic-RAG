"""Pydantic v2 request/response models for all routes."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, model_validator

# --- Auth / users ---
class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    full_name: str = ""


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    is_active: bool
    is_superuser: bool
    created_at: datetime | None = None
    model_config = {"from_attributes": True}


# --- Workspaces ---
class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1)
    slug: str | None = None


class WorkspaceOut(BaseModel):
    id: str
    name: str
    slug: str
    owner_id: str
    created_at: datetime | None = None
    model_config = {"from_attributes": True}


class MemberAdd(BaseModel):
    user_id: str | None = None
    email: EmailStr | None = None
    role: Literal["owner", "admin", "member", "viewer"] = "member"


class MemberRoleUpdate(BaseModel):
    role: Literal["owner", "admin", "member", "viewer"]


class MembershipOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    role: str
    model_config = {"from_attributes": True}


# --- Knowledge bases / documents ---
class KBCreate(BaseModel):
    name: str = Field(min_length=1)
    description: str = ""
    retrieval_config: dict = Field(default_factory=dict)


class KBOut(BaseModel):
    id: str
    workspace_id: str
    name: str
    description: str
    retrieval_config: dict = Field(default_factory=dict)
    created_at: datetime | None = None
    model_config = {"from_attributes": True}


class DocumentOut(BaseModel):
    id: str
    knowledge_base_id: str
    workspace_id: str
    filename: str
    content_type: str
    size_bytes: int
    status: str
    version: int
    page_count: int
    error_message: str = ""
    created_at: datetime | None = None
    model_config = {"from_attributes": True}


class IngestionJobOut(BaseModel):
    id: str
    document_id: str
    status: str
    progress: int
    error_message: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None
    model_config = {"from_attributes": True}


# --- Chat / retrieval ---
class ChatRequest(BaseModel):
    conversation_id: str | None = None
    knowledge_base_id: str | None = None
    workspace_id: str
    message: str = Field(min_length=1)
    stream: bool = False


class CitationOut(BaseModel):
    chunk_id: str | None = None
    document_id: str | None = None
    document_name: str | None = None
    page_number: int | None = None
    text: str = ""
    score: float | None = None


class AgentRunOut(BaseModel):
    agent_name: str
    status: str
    output_text: str = ""
    latency_ms: int = 0
    trace_id: str = ""


class ChatResponse(BaseModel):
    answer: str
    citations: list[CitationOut] = Field(default_factory=list)
    agent_runs: list[AgentRunOut] = Field(default_factory=list)
    trace_id: str
    latency_ms: int
    conversation_id: str | None = None


class RetrievalRequest(BaseModel):
    query: str = Field(min_length=1)
    knowledge_base_id: str | None = None
    workspace_id: str | None = None
    top_k: int = Field(default=5, ge=1, le=50)
    mode: Literal["dense", "bm25", "hybrid"] = "hybrid"
    threshold: float | None = None


class RetrievalChunkOut(BaseModel):
    chunk_id: str
    document_id: str | None = None
    text: str
    score: float
    page_number: int | None = None


class RetrievalResponse(BaseModel):
    chunks: list[RetrievalChunkOut]
    mode: str
    latency_ms: int


class LegacyInvokeRequest(BaseModel):
    # Upstream clients send either `query` (original) or `user_input`.
    query: str | None = None
    user_input: str | None = None
    conversation_id: str | None = None
    workspace_id: str | None = None
    knowledge_base_id: str | None = None

    @model_validator(mode="after")
    def _alias_user_input(self):
        if not self.query and self.user_input:
            self.query = self.user_input
        if not self.query:
            raise ValueError("Provide `query` or `user_input`")
        return self


# --- Eval ---
class EvalDatasetCreate(BaseModel):
    name: str = Field(min_length=1)
    workspace_id: str


class EvalDatasetOut(BaseModel):
    id: str
    workspace_id: str
    name: str
    model_config = {"from_attributes": True}


class EvalQuestionCreate(BaseModel):
    question: str = Field(min_length=1)
    reference_answer: str | None = None
    expected_sources: list[str] = Field(default_factory=list)


class EvalQuestionOut(BaseModel):
    id: str
    dataset_id: str
    question: str
    reference_answer: str | None = None
    expected_sources: list[str] = Field(default_factory=list)
    model_config = {"from_attributes": True}


class EvalRunCreate(BaseModel):
    dataset_id: str
    config: dict = Field(default_factory=dict)


class EvalRunOut(BaseModel):
    id: str
    dataset_id: str
    config: dict = Field(default_factory=dict)
    status: str
    model_config = {"from_attributes": True}


class EvalResultOut(BaseModel):
    id: str
    eval_run_id: str
    question_id: str
    answer: str
    faithfulness: float | None = None
    answer_relevancy: float | None = None
    context_precision: float | None = None
    context_recall: float | None = None
    citation_coverage: float | None = None
    latency_ms: int = 0
    tokens_used: int = 0
    model_config = {"from_attributes": True}


class AnalyticsOut(BaseModel):
    counts: dict = Field(default_factory=dict)
    avg_latency_ms: float | None = None
    error_rate: float | None = None
    total_tokens: int = 0
    ingestion: dict = Field(default_factory=dict)


class ConversationOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    knowledge_base_id: str | None = None
    title: str
    created_at: datetime | None = None
    model_config = {"from_attributes": True}


class ConversationRename(BaseModel):
    title: str = Field(min_length=1)


class FeedbackCreate(BaseModel):
    rating: Literal["up", "down"]
    comment: str = ""
