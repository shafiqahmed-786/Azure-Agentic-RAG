# Database Schema

> Status: planned per the build contract. Table/column names below are
> the contract schema for `platform/backend` (SQLAlchemy + Alembic).
> They have not been verified against migration files, which did not
> exist when this document was written.

## ER diagram

```mermaid
erDiagram
    users ||--o{ workspace_members : "is member of"
    users ||--o{ conversations : "owns"
    users ||--o{ evaluations : "creates"
    workspaces ||--o{ workspace_members : "has"
    workspaces ||--o{ knowledge_bases : "has"
    workspaces ||--o{ conversations : "has"
    workspaces ||--o{ evaluations : "has"
    knowledge_bases ||--o{ documents : "contains"
    knowledge_bases ||--o{ conversations : "used by"
    documents ||--o{ chunks : "split into"
    conversations ||--o{ messages : "has"
    conversations ||--o{ agent_runs : "traced by"
    messages ||--o{ message_citations : "cites"
    chunks ||--o{ message_citations : "cited as"
    agent_runs ||--o{ agent_run_steps : "has steps"
    evaluations ||--o{ evaluation_items : "has"
    evaluation_items ||--o{ evaluation_results : "scored as"
```

## Tables

### `users`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `email` | citext, unique, not null | Login identifier |
| `password_hash` | text, not null | bcrypt (never a plaintext password) |
| `display_name` | text | |
| `is_active` | bool, default true | Deactivated users cannot log in |
| `created_at` / `updated_at` | timestamptz | |

### `workspaces`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `name` | text, not null | |
| `slug` | text, unique, not null | URL-safe identifier |
| `owner_id` | UUID → `users.id` | |
| `created_at` / `updated_at` | timestamptz | |

### `workspace_members`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `workspace_id` | UUID → `workspaces.id`, cascade delete | |
| `user_id` | UUID → `users.id`, cascade delete | |
| `role` | enum `owner \| admin \| member \| viewer` | See RBAC in [`SECURITY.md`](SECURITY.md#rbac) |
| `created_at` | timestamptz | |
| Unique | `(workspace_id, user_id)` | |

### `knowledge_bases`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `workspace_id` | UUID → `workspaces.id`, cascade delete | |
| `name` | text, not null | |
| `description` | text | |
| `chunk_size` | int, default 1000 | Overridable per KB |
| `chunk_overlap` | int, default 200 | |
| `top_k` | int, default 5 | Default retrieval depth |
| `embedding_model` | text | Model used at ingestion time; changing it requires re-ingestion |
| `created_at` / `updated_at` | timestamptz | |

### `documents`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `knowledge_base_id` | UUID → `knowledge_bases.id`, cascade delete | |
| `filename` | text, not null | Original upload name; the frontend exposes it as `name` |
| `content_type` | text | As detected, not just as claimed; frontend field `mime_type` |
| `size_bytes` | bigint | Frontend field `file_size` |
| `storage_path` | text | Path under `UPLOAD_DIR` |
| `status` | enum `queued \| processing \| indexed \| failed` | Frontend-verified: the terminal success state is `indexed`, not `ready` |
| `error_message` | text, nullable | User-safe message only; no stack traces |
| `chunk_count` | int, default 0 | |
| `uploaded_by_id` | UUID → `users.id` | |
| `created_at` / `updated_at` | timestamptz | |

### `chunks`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `document_id` | UUID → `documents.id`, cascade delete | |
| `knowledge_base_id` | UUID → `knowledge_bases.id` | Denormalised for fast scoped search |
| `chunk_index` | int, not null | Order within the document |
| `content` | text, not null | |
| `embedding` | `vector(1536)` | pgvector; dimension = `EMBEDDING_DIMENSIONS` |
| `metadata` | jsonb | `page`, `char_start`, `char_end`, `source_uri`, … |
| `created_at` | timestamptz | |

**Indexes (planned):** HNSW or IVFFlat on `embedding` with cosine
distance (`vector_cosine_ops`); btree on
`(knowledge_base_id, document_id)`; GIN on `metadata` if filtered
search is added. The exact index type is a migration decision — HNSW
is preferred for read-heavy KBs, IVFFlat for bulk-load-heavy ones.

### `conversations`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `workspace_id` | UUID → `workspaces.id`, cascade delete | |
| `knowledge_base_id` | UUID → `knowledge_bases.id`, nullable | Active KB for the conversation |
| `user_id` | UUID → `users.id` | |
| `title` | text | Auto-generated from first message (planned) |
| `created_at` / `updated_at` | timestamptz | |

### `messages`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `conversation_id` | UUID → `conversations.id`, cascade delete | |
| `role` | enum `user \| assistant \| system` | |
| `content` | text, not null | |
| `agent_run_id` | UUID → `agent_runs.id`, nullable | Assistant messages link their trace |
| `created_at` | timestamptz | |

### `message_citations`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `message_id` | UUID → `messages.id`, cascade delete | |
| `chunk_id` | UUID → `chunks.id` | |
| `score` | float | Retrieval/rerank score at answer time |
| Unique | `(message_id, chunk_id)` | |

### `agent_runs` / `agent_run_steps`

| Column (`agent_runs`) | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `conversation_id` | UUID → `conversations.id`, cascade delete | |
| `user_id` | UUID → `users.id` | |
| `route` | text | Agent chosen, e.g. `docsearch` |
| `confidence` | float, nullable | Router confidence |
| `fallback` | bool, default false | True when DocSearch fallback was used |
| `status` | enum `running \| completed \| failed` | |
| `error` | text, nullable | User-safe error |
| `usage_prompt_tokens` / `usage_completion_tokens` | int, default 0 | `0` under the mock provider |
| `started_at` / `ended_at` | timestamptz | |

`agent_run_steps`: `id`, `agent_run_id` (FK, cascade), `agent` (text),
`status`, `detail` (jsonb), `latency_ms`, `started_at`, `ended_at`.

> Frontend note (verified): the agents page lists runs via
> `GET /api/v1/agent-runs?trace_id=...` and expects
> `AgentRun { id, trace_id, agent_name, status, latency_ms?, input?,
> output?, created_at? }` — i.e. per-agent rows keyed by `trace_id`,
> not the single-run detail shape above. The backend must satisfy the
> frontend list shape; the detail shape above is the planned contract
> for `GET /api/v1/agent-runs/{id}`.

### `evaluations`, `evaluation_items`, `evaluation_results`

- `evaluations`: `id`, `workspace_id` (FK), `knowledge_base_id` (FK),
  `name`, `created_by_id`, `created_at`.
- `evaluation_items`: `id`, `evaluation_id` (FK, cascade), `question`,
  `expected_answer` (nullable), `gold_chunk_ids` (UUID array).
- `evaluation_results`: `id`, `evaluation_id` (FK), `item_id` (FK),
  `agent_run_id` (FK, nullable), `hit_at_k` (bool), `groundedness`
  (float, nullable), `answer` (text), `created_at`.

### `analytics_events` (planned)

Append-only: `id`, `workspace_id`, `event_type`
(`chat | fallback | ingestion | evaluation | login`), `payload`
(jsonb), `created_at`. Aggregated by the analytics service; raw events
are the audit trail. Retention policy is an operator decision (not
specified in this edition).

## Migrations

Alembic, under `platform/backend/alembic/` (planned). Rules:

- Every schema change ships as a numbered migration; no direct DDL
  against a deployed database.
- Embedding-dimension changes are **destructive by design**: the
  migration must drop and re-create the vector column, and operators
  must re-ingest affected knowledge bases afterwards.
- `make migrate` applies migrations; `make migrate-new MSG="..."` creates
  one (see [`LOCAL_DEVELOPMENT.md`](LOCAL_DEVELOPMENT.md)).

## What this schema deliberately avoids

- No vector data outside Postgres (no separate vector DB to keep in sync).
- No soft-delete: deleting a workspace cascades. Operators who need
  retention should back up before deleting.
- No PII beyond email/display name; no passwords in any form except the
  bcrypt hash.
