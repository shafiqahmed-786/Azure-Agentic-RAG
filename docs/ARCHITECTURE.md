# Architecture

> Status note (verified 2026-12-03 at packaging): the backend
> (`platform/backend`) and frontend (`platform/frontend`) are built and
> verified — backend pytest 51 passed, frontend typecheck/lint/build green,
> live smoke test passed (see `IMPLEMENTATION_REPORT.md`). Component names,
> module paths and route names below match the real code; anything not yet
> implemented is labelled **planned**. Docker was not run in this build
> environment.

## System overview

```mermaid
flowchart TB
    User([User / browser]) --> FE[Next.js frontend<br/>platform/frontend :3000]
    FE -->|REST + SSE<br/>JWT Bearer| API[FastAPI backend<br/>platform/backend :8000]
    API --> PG[(PostgreSQL 16 + pgvector<br/>app data + vectors)]
    API --> RD[(Redis 7<br/>RQ queue)]
    RD --> WK[RQ worker<br/>same backend image<br/>ingestion jobs]
    API --> LLM[LLM provider layer<br/>mock default<br/>Azure OpenAI / OpenAI / Ollama]
    API -.->|optional| AZS[Azure AI Search]
    API -.->|optional| TV[Tavily web search]
    API -.->|optional| CDB[CosmosDB checkpointer<br/>upstream legacy]
    WK --> PG
    WK --> LLM
```

## Components

### Frontend — `platform/frontend` (Next.js, planned)

Replaces the upstream Streamlit app (`apps/frontend/app/`, preserved).
Pages, per the contract: sign-in, workspace switcher, knowledge-base
manager (upload + ingestion status), chat (streaming, citations, agent
trace panel), retrieval playground, evaluations, analytics dashboard,
provider/settings admin. Talks to the backend only through `/api/v1`
(plus the deprecated legacy routes are **not** used by the new frontend).
Auth state: JWT access token in `localStorage` (verified in the
frontend: `src/lib/api.ts` stores `ars_token` plus the refresh token in
`localStorage`). That is a known XSS trade-off versus an httpOnly
cookie — recorded here honestly rather than described as a cookie, and
flagged as a hardening item in [`SECURITY.md`](SECURITY.md).

### Backend — `platform/backend` (FastAPI, planned)

Single FastAPI application (`app.main:app`), layered as:

| Layer | Responsibility |
| --- | --- |
| `app/api/v1/` | Route modules: auth, workspaces, knowledge_bases, documents, ingestion, chat, conversations, agent_runs, retrieval, evaluations, analytics, providers, health |
| `app/services/` | Business logic: chat orchestration, retrieval, ingestion, evaluation scoring, analytics aggregation |
| `app/agents/` | Supervisor router + DocSearch / SQL / CSV / Web / API agents (see [`AGENT_ORCHESTRATION.md`](AGENT_ORCHESTRATION.md)) |
| `app/rag/` | Chunking, embedding client, pgvector store, heuristic reranker (see [`RAG_PIPELINE.md`](RAG_PIPELINE.md)) |
| `app/providers/` | LLM provider adapters: mock, Azure OpenAI, OpenAI, Ollama |
| `app/db/` | SQLAlchemy models, session, Alembic migrations |
| `app/core/` | Settings (from `.env`), security (JWT/bcrypt), logging |
| `app/workers/` | RQ job functions for ingestion |

The upstream legacy FastAPI app (`apps/backend/fastapi/app/server.py`,
preserved) is **not** the deployed backend; its `/invoke`, `/batch`,
`/stream` endpoints are re-implemented as deprecated shims in the new
API — see [`API_REFERENCE.md`](API_REFERENCE.md#legacy-endpoints-deprecated)
and [`MIGRATION_GUIDE.md`](MIGRATION_GUIDE.md).

### Data plane

- **PostgreSQL 16 + pgvector** (`pgvector/pgvector:pg16`): the only
  required datastore. Holds users, workspaces, memberships, knowledge
  bases, documents, chunks + embeddings, conversations, messages,
  agent runs, evaluations and analytics events. Schema:
  [`DATABASE_SCHEMA.md`](DATABASE_SCHEMA.md).
- **Redis 7** (`redis:7-alpine`): RQ job queue only. No application state
  that cannot be rebuilt lives here; ingestion jobs are re-enqueueable.
- **Upload volume** (`uploads`): original uploaded files, referenced by
  `documents.storage_path`. Backed up with the database; files are never
  the sole copy of extracted text (chunks live in Postgres).

### Worker

The `worker` compose service runs the same backend image with
`rq worker ... default ingestion`. It performs chunking, embedding and
indexing so uploads return immediately and ingestion status can be
polled (`GET /api/v1/documents/{id}`). One worker is the default; scale
by adding replicas — jobs are idempotent per document (re-ingestion
replaces that document's chunks in a transaction).

### LLM provider layer (planned)

A single `LLMProvider` interface with `chat()` and `embed()` methods.
Selection is by `LLM_PROVIDER` (`mock` default). The mock provider
returns deterministic text assembled from retrieved chunks so the whole
pipeline — retrieval, reranking, citations, SSE streaming — can be
exercised and tested with no paid key and no network egress. Real
providers are thin adapters over `httpx` calls to Azure OpenAI / OpenAI /
Ollama. Embeddings follow the same switch via `EMBEDDING_PROVIDER`.

### Optional upstream services

- **Azure AI Search**: optional alternative vector index. Not required;
  when unconfigured, retrieval uses pgvector only.
- **CosmosDB checkpointer**: upstream LangGraph checkpointer code is
  preserved (`common/cosmosdb_checkpointer.py`); the new backend persists
  conversation state in PostgreSQL by default.
- **Tavily**: enables the Web agent. Without a key the agent is disabled
  and the supervisor never routes to it.
- **Bot Framework / Direct Line**: legacy channel, preserved under
  `apps/backend/botservice/`; not part of the new deployment topology.

## Request flows

### Chat (streaming)

```mermaid
sequenceDiagram
    participant U as User
    participant F as Frontend
    participant B as Backend /api/v1/chat
    participant S as Supervisor
    participant R as Retriever (pgvector)
    participant L as LLM provider
    U->>F: message
    F->>B: POST /chat/stream (SSE)
    B->>S: route query
    S->>R: retrieve top-k chunks
    R-->>S: chunks + scores
    S->>L: grounded prompt + context
    L-->>B: tokens
    B-->>F: SSE: agent_start, token*, citation, agent_end, done
```

### Ingestion (async)

```mermaid
sequenceDiagram
    participant U as User
    participant B as Backend
    participant Q as Redis / RQ
    participant W as Worker
    participant P as PostgreSQL
    U->>B: POST /documents (upload)
    B->>P: document row, status=queued
    B->>Q: enqueue ingest(document_id)
    B-->>U: 202 + document id
    Q->>W: job
    W->>W: parse, chunk, embed
    W->>P: chunks + embeddings, status=ready
    U->>B: GET /documents/{id} (poll status)
```

## Deployment topology (compose)

```mermaid
flowchart LR
    subgraph host [Docker host]
        FE[frontend :3000]
        BE[backend :8000]
        WK[worker]
        PG[(postgres :5432)]
        RD[(redis :6379)]
    end
    FE --> BE
    BE --> PG
    BE --> RD
    WK --> PG
    WK --> RD
```

See [`DEPLOYMENT.md`](DEPLOYMENT.md) for the compose file walkthrough,
production checklist and the preserved Azure/Bicep path.

## Azure topology (V2)

V2 adds an Azure deployment mode alongside the local compose topology. The full treatment is
in [`AZURE_ARCHITECTURE.md`](AZURE_ARCHITECTURE.md); the short version:

```mermaid
flowchart TB
    User([User / browser]) --> FE[Next.js frontend<br/>App Service / Static Web Apps]
    FE -->|REST + SSE, JWT| API[FastAPI backend<br/>App Service]
    API --> PG[(Azure Database for PostgreSQL + pgvector)]
    API --> RD[(Azure Cache for Redis)]
    RD --> WK[RQ worker<br/>WebJob / separate app]
    API --> AOAI[Azure OpenAI<br/>chat + embeddings]
    API --> AZS[Azure AI Search<br/>vector search — read only]
    API --> CDB[(Cosmos DB checkpointer)]
    API -.->|doc-only| KV[Key Vault]
    API -.->|doc-only| MON[Azure Monitor]
```

### Local vs Azure modes

| | Local (default) | Azure |
| --- | --- | --- |
| Vector store | pgvector (Postgres) | pgvector on managed Postgres; Azure AI Search optional for reads |
| Queue | Local Redis | Azure Cache for Redis |
| LLM | mock (default) | Azure OpenAI (`LLM_PROVIDER=azure_openai`) |
| Secrets | `.env` | Key Vault references / managed identity (target — env vars today) |
| Uploads | Local disk (`./uploads`) | Blob Storage (target — local disk today) |
| Observability | stdout + `/analytics` | Azure Monitor (target) |

The deployment profile is reported by the backend health endpoint
(`GET /api/v1/providers/azure-health`, field `profile`) and shown on the frontend Azure
Integrations page (`/azure`); the page falls back to `Local` when the endpoint is absent.
Implemented Azure integrations (verified in code): Azure OpenAI (REST), Azure AI Search vector
search (read-only — `add_chunks`/`delete_document` raise `NotImplementedError`), Cosmos DB lazy
checkpointer. Documentation only: Document Intelligence, Azure ML, Blob Storage, Key Vault,
Azure SQL, Azure Monitor, Functions, AKS, DevOps pipelines. **LIVE TEST NOT PERFORMED — no Azure
subscription in this build environment.**

## Design principles

1. **Mock-first, paid-optional.** The product must run with zero keys.
2. **One required database.** Postgres + pgvector; everything else is
   optional, so local and small deployments stay simple.
3. **Async ingestion.** Uploads never block on embedding.
4. **Every answer cites its chunks.** Citations are first-class SSE
   events and stored with the message, not decoration.
5. **Legacy preserved, not deleted.** Upstream code stays readable under
   `common/`, `apps/`, `notebooks/`; the new platform is additive.
6. **Honest defaults.** Where the build cannot do something well yet
   (neural reranking, cross-encoder scoring), it says so instead of
   faking it — see [`AI_ENGINEERING_DECISIONS.md`](AI_ENGINEERING_DECISIONS.md).

## What is not in this architecture

- No separate search microservice; retrieval is a module inside the
  backend, backed by pgvector.
- No message broker beyond Redis/RQ; no Kafka, no event bus.
- No multi-region or HA story in this edition — single Postgres, single
  Redis. See [`DEPLOYMENT.md`](DEPLOYMENT.md#scaling-notes).
