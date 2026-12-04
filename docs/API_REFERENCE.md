# API Reference — Agentic RAG Studio 2.0.0

> **Source of truth:** this document was written from the running
> application's OpenAPI schema (`GET /openapi.json`, 40 API paths) and
> verified against `platform/backend/app/routers/*.py` and
> `platform/backend/app/schemas.py` on 2026-12-03. If a client disagrees
> with this document, the OpenAPI schema wins.
>
> Base URL: `http://localhost:8000`. All `/api/v1` routes require a
> `Authorization: Bearer <access_token>` header unless marked "no auth".
> Errors use FastAPI's envelope: `{"detail": "..."}`. List endpoints
> support `?skip=0&limit=50` (limit max 100). IDs are UUID strings.

## Auth — `/api/v1/auth`

| Method & path | Auth | Description |
| --- | --- | --- |
| `POST /api/v1/auth/register` | no auth | Create user `{email, password, full_name?}` → `201 UserOut {id, email, full_name, is_active, is_superuser}` |
| `POST /api/v1/auth/login` | no auth | `{email, password}` → `TokenResponse {access_token, refresh_token, token_type: "bearer"}` |
| `POST /api/v1/auth/refresh` | no auth | `{refresh_token}` → new `TokenResponse` |
| `POST /api/v1/auth/logout` | Bearer | Stateless JWT: no server-side revocation; returns `{"detail": "Logged out (discard tokens client-side)"}` |
| `GET /api/v1/auth/me` | Bearer | Current user `UserOut` |

Passwords are hashed with bcrypt directly (`hashpw`/`gensalt`/`checkpw`).
Access tokens expire after 30 minutes by default
(`ACCESS_TOKEN_EXPIRE_MINUTES`); refresh tokens after 7 days
(`REFRESH_TOKEN_EXPIRE_DAYS`). There are no default users and no default
passwords.

## Health — `GET /health` (no auth)

`GET /health` (note: root path, **not** `/api/v1/health`) returns
`{"status": "ok", "provider": "<llm_provider>", "database": "ok|unavailable", "redis": "ok|unavailable"}`.
It never raises when Redis or the database is down. `GET /` returns
`{"name": "Agentic RAG Studio", "version": "2.0.0", "docs": "/docs"}`.
Interactive docs: `GET /docs` (Swagger UI), `GET /redoc`.

## Users — `/api/v1/users`

| Method & path | Role | Description |
| --- | --- | --- |
| `GET /api/v1/users/me` | any user | Current user `UserOut` |
| `GET /api/v1/users` | admin (`is_superuser`) | List all users |

## Workspaces — `/api/v1/workspaces`

| Method & path | Role | Description |
| --- | --- | --- |
| `POST /api/v1/workspaces` | any authenticated user | Create workspace `{name, slug?}` → `201 WorkspaceOut`; creator becomes `owner` |
| `GET /api/v1/workspaces` | — | List workspaces the user belongs to |
| `GET /api/v1/workspaces/{workspace_id}` | member+ | Get one workspace |
| `DELETE /api/v1/workspaces/{workspace_id}` | owner | Delete workspace |
| `GET /api/v1/workspaces/{workspace_id}/members` | member+ | List members + roles |
| `POST /api/v1/workspaces/{workspace_id}/members` | admin+ | Add member `{user_id, role}` → `201 MembershipOut` |
| `PATCH /api/v1/workspaces/{workspace_id}/members/{user_id}` | admin+ | Change role `{role}` |

Roles form a hierarchy `owner > admin > member > viewer`. Every
workspace-scoped route below enforces membership first: a user who is
not a member gets `404` (not `403`) so workspace existence is not leaked
to non-members, except where the route explicitly returns `403` for an
insufficient role. There is no `PATCH /api/v1/workspaces/{id}` rename
endpoint and no `DELETE .../members/{user_id}` endpoint in this edition.

## Knowledge bases — `/api/v1/workspaces/{workspace_id}/knowledge-bases`

| Method & path | Role | Description |
| --- | --- | --- |
| `POST /api/v1/workspaces/{workspace_id}/knowledge-bases` | member+ | Create `{name, description?}` → `201 KBOut` |
| `GET /api/v1/workspaces/{workspace_id}/knowledge-bases` | member+ | List KBs in the workspace |
| `GET /api/v1/workspaces/{workspace_id}/knowledge-bases/{kb_id}` | member+ | Get one KB |
| `DELETE /api/v1/workspaces/{workspace_id}/knowledge-bases/{kb_id}` | admin+ | Delete KB (documents and chunks are removed with it) |

## Documents — `/api/v1/workspaces/{workspace_id}/knowledge-bases/{kb_id}/documents`

| Method & path | Role | Description |
| --- | --- | --- |
| `POST .../documents` | member+ | Upload `multipart/form-data` with field **`file`** only → `201 DocumentOut`. Accepted: `.pdf .docx .txt .md .csv .json`; max size `MAX_UPLOAD_MB` (default 25). Ingestion runs in the background (RQ worker, or synchronously when Redis is unavailable). |
| `GET .../documents` | member+ | List documents + ingestion status |
| `GET .../documents/{document_id}` | member+ | Get one document |
| `DELETE .../documents/{document_id}` | member+ | Delete document + its chunks |
| `POST .../documents/{document_id}/reindex` | member+ | Re-run ingestion → `IngestionJobOut` |

`DocumentOut {id, knowledge_base_id, workspace_id, filename, content_type,
size_bytes, status, version, page_count, error_message}` where `status` is
`queued | processing | indexed | failed`.

## Ingestion — `/api/v1/workspaces/{workspace_id}/ingestion`

| Method & path | Role | Description |
| --- | --- | --- |
| `GET /api/v1/workspaces/{workspace_id}/ingestion` | member+ | List ingestion jobs (filter `?document_id=...`) |
| `GET /api/v1/workspaces/{workspace_id}/ingestion/{job_id}` | member+ | One job `IngestionJobOut {id, document_id, status, progress, error_message, started_at, finished_at}` |

There is no `POST /api/v1/ingestion/retry/{document_id}` endpoint; use
document re-index instead.

## Chat — `/api/v1/workspaces/{workspace_id}/chat`

### `POST /api/v1/workspaces/{workspace_id}/chat` (non-streaming)

Request `ChatRequest`:

```json
{ "workspace_id": "uuid", "message": "What did the trial show?",
  "conversation_id": "uuid (optional — omitted to start a new conversation)",
  "knowledge_base_id": "uuid (optional)", "stream": false }
```

Response `200 ChatResponse`:

```json
{ "answer": "...", "citations": [ { "chunk_id": "uuid", "document_id": "uuid",
    "document_name": "paper.pdf", "page_number": 3, "text": "...",
    "score": 0.81 } ],
  "agent_runs": [ { "agent_name": "supervisor", "status": "completed",
    "output_text": "...", "latency_ms": 12, "trace_id": "uuid" } ],
  "trace_id": "uuid", "latency_ms": 940, "conversation_id": "uuid" }
```

The chat runs the LangGraph supervisor graph (or the deterministic
fallback router when no LLM is configured), persists the conversation,
messages, and agent runs, and returns citations with document name and
page number. If no conversation exists for `conversation_id`, one is
created automatically from the message (title = first 80 characters);
there is no separate `POST /conversations` create endpoint.

### `POST /api/v1/workspaces/{workspace_id}/chat/stream` (SSE)

Same request body. Server-Sent Events, one JSON object per event:

| Event | Data |
| --- | --- |
| `agent_start` | `{"agent": "<name>"}` |
| `agent_end` | `{"agent": "<name>", "status": "<status>"}` |
| `token` | `{"token": "<full answer text>"}` |
| `citation` | The `CitationOut` object itself |
| `done` | `{"trace_id": "...", "latency_ms": 0, "conversation_id": "..."}` |
| `error` | `{"detail": "..."}` |

Honest streaming note: the graph runs to completion first and the events
are then emitted from the finished result, so `token` carries the whole
answer at once rather than token-by-token LLM deltas. If streaming fails
before any token is emitted, the frontend retries once via non-streaming
`POST .../chat`.

### Conversations

| Method & path | Role | Description |
| --- | --- | --- |
| `GET /api/v1/workspaces/{workspace_id}/chat/conversations` | member+ | List conversations |
| `PATCH /api/v1/workspaces/{workspace_id}/chat/conversations/{conversation_id}` | member+ | Rename `{title}` |
| `DELETE /api/v1/workspaces/{workspace_id}/chat/conversations/{conversation_id}` | member+ | Delete conversation |

There is no `GET /conversations/{id}` detail endpoint and no
`GET /conversations/{id}/messages` endpoint in this edition; message
history is returned through the chat flow and the conversation list.

### Feedback

`POST /api/v1/workspaces/{workspace_id}/chat/messages/{message_id}/feedback`
(member+) — `{rating: "up"|"down", comment?}` → `201`. The frontend's
chat thumbs currently store feedback locally only and do not call this
endpoint (see `IMPLEMENTATION_REPORT.md`).

## Agent runs — `/api/v1/workspaces/{workspace_id}/agent-runs`

| Method & path | Role | Description |
| --- | --- | --- |
| `GET /api/v1/workspaces/{workspace_id}/agent-runs` | member+ | List agent runs (paginated) |
| `GET /api/v1/workspaces/{workspace_id}/agent-runs/trace/{trace_id}` | member+ | All runs for one trace id |

`AgentRunOut {agent_name, status, output_text, latency_ms, trace_id,
tokens_used}`. There is no `GET /agent-runs/{id}` endpoint and no
`?trace_id=` query filter; use the `/trace/{trace_id}` path. A trace id
links a chat response to its underlying agent execution.

## Retrieval & playground — `/api/v1/workspaces/{workspace_id}/retrieval`

### `POST /api/v1/workspaces/{workspace_id}/retrieval/search`

Request `RetrievalRequest`:

```json
{ "workspace_id": "uuid", "query": "hybrid retrieval", "knowledge_base_id": "uuid (optional)",
  "top_k": 5, "mode": "dense | bm25 | hybrid", "threshold": 0.0 }
```

Response `200 RetrievalResponse {chunks: RetrievalChunkOut[], mode, latency_ms}`:

```json
{ "chunks": [ { "chunk_id": "uuid", "document_id": "uuid", "text": "...",
    "score": 0.81, "page_number": 3 } ],
  "mode": "hybrid", "latency_ms": 42 }
```

### `POST /api/v1/workspaces/{workspace_id}/retrieval/playground/compare`

Same request shape (without `mode`). Returns an object with one result
set per mode:

```json
{ "dense": { "chunks": ["..."], "mode": "dense", "latency_ms": 12 },
  "bm25":  { "chunks": ["..."], "mode": "bm25",  "latency_ms": 8 },
  "hybrid":{ "chunks": ["..."], "mode": "hybrid","latency_ms": 21 } }
```

Retrieval is dense (pgvector / in-memory cosine) + pure-Python BM25 fused
by reciprocal-rank fusion (k=60), with deduplication, a threshold filter,
and context compression. Reranking is a deterministic local token-overlap
heuristic, explicitly labelled as such in code — it is **not** a
cross-encoder; no cross-encoder is installed or claimed.

## Evaluations — `/api/v1/workspaces/{workspace_id}/evaluations`

| Method & path | Role | Description |
| --- | --- | --- |
| `POST /api/v1/workspaces/{workspace_id}/evaluations/datasets` | member+ | Create dataset `{name, workspace_id}` → `201 EvalDatasetOut` (no `description` field, no inline questions) |
| `GET /api/v1/workspaces/{workspace_id}/evaluations/datasets` | member+ | List datasets |
| `POST /api/v1/workspaces/{workspace_id}/evaluations/datasets/{dataset_id}/questions` | member+ | Add question `{question, reference_answer?, expected_sources?}` → `201 EvalQuestionOut` |
| `GET /api/v1/workspaces/{workspace_id}/evaluations/datasets/{dataset_id}/questions` | member+ | List questions |
| `POST /api/v1/workspaces/{workspace_id}/evaluations/runs` | member+ | Start a run `{dataset_id, config: {}}` → `201 EvalRunOut {id, dataset_id, config, status}`. Runs execute synchronously and return completed. |
| `GET /api/v1/workspaces/{workspace_id}/evaluations/runs` | member+ | List runs |
| `GET /api/v1/workspaces/{workspace_id}/evaluations/runs/{run_id}/results` | member+ | Per-question `EvalResultOut {id, eval_run_id, question_id, answer, faithfulness, answer_relevancy, context_precision, context_recall, citation_coverage, latency_ms, tokens_used}` |

There is no `GET /evaluations/runs/{id}` single-run endpoint; use the
run returned by the `POST` plus `.../runs/{id}/results`. Metrics are
computed deterministically from the actual run (token overlap against
retrieved context / reference answers); no scores are fabricated. When no
reference answer exists, context recall is `null`, not zero.

## Analytics — `/api/v1/workspaces/{workspace_id}/analytics`

| Method & path | Role | Description |
| --- | --- | --- |
| `GET /api/v1/workspaces/{workspace_id}/analytics/overview` | member+ | `AnalyticsOut {counts: {conversations, messages, documents, agent_runs}, avg_latency_ms, error_rate, total_tokens, ingestion: {total, completed, failed}}` |
| `GET /api/v1/workspaces/{workspace_id}/analytics/timeseries` | member+ | Per-day query/latency series for charts |

Analytics are per-workspace; there is no cross-workspace aggregation
endpoint. There are no `/analytics/routing` or `/analytics/latency`
endpoints in this edition.

## Providers — `/api/v1/providers`

| Method & path | Role | Description |
| --- | --- | --- |
| `GET /api/v1/providers` | Bearer | `{active_provider, providers: [{provider, configured, detail}]}` — secret values are never returned. Providers listed: `mock`, `azure_openai`, `openai`, `ollama`, `azure_search`, `tavily`. |
| `GET /api/v1/providers/settings` | Bearer | Current runtime provider settings (non-secret) |
| `PUT /api/v1/providers/settings` | Bearer | Session-only in-memory overrides; they do **not** persist to `.env` and are lost on restart |

Provider switching at runtime is **not** supported — change
`LLM_PROVIDER` in `.env` and restart. Keys are set via environment only,
never via the API. There is no `GET /providers/{name}/status` endpoint.

## Legacy endpoints (deprecated)

Preserved for compatibility with the upstream FastAPI app
(`apps/backend/fastapi/app/server.py`: `AskRequest{user_input, thread_id}`,
`AskResponse{final_answer}`, `BatchRequest{questions, thread_id}`,
`BatchResponse{answers}`). They are **deprecated**: new clients must use
`/api/v1/workspaces/{id}/chat`.

> **Security note:** unlike the v1 routes, the legacy endpoints are
> **unauthenticated**, exactly as in the upstream project. Do not expose
> them publicly without a reverse proxy or auth in front; they are kept
> only for backward compatibility with existing upstream clients.

| Legacy | Behaviour | Notes |
| --- | --- | --- |
| `POST /invoke` | Runs the agent graph once | Accepts `{query}` **or** the upstream `{user_input}` (both accepted; `thread_id` maps to a conversation). Returns `{answer, trace_id, citations, agent_trace}` — **not** the upstream `{final_answer}` shape. Requires a configured LLM provider, else `503`. |
| `POST /batch` | Runs the graph once per question | Body is a JSON array of invoke requests → array of invoke responses. |
| `POST /stream` | SSE | Emits `token` then `done` events (single-shot, not per-node streaming). |

A removal date is **not** set. If they are removed, it will be a major
version bump announced in [`PROJECT_CHANGELOG.md`](PROJECT_CHANGELOG.md).
