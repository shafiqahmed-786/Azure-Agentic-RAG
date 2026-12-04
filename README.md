# Agentic RAG Studio — Enterprise Edition

A multi-agent Retrieval-Augmented Generation (RAG) platform rebuilt from the
upstream Microsoft workshop accelerator
[`pablomarin/RAG-Agents-Accelerator`](https://github.com/pablomarin/RAG-Agents-Accelerator)
(MIT License, Copyright (c) Microsoft Corporation — see [`LICENSE.txt`](LICENSE.txt)
and [`docs/ORIGINAL_README.md`](docs/ORIGINAL_README.md)).

The original was a 3–5 day workshop proof-of-concept: LangChain/LangGraph
supervisor agents over Azure AI Search, Azure OpenAI, CosmosDB checkpointer,
a FastAPI backend (`/invoke`, `/batch`, `/stream`) and a Streamlit frontend.
This edition turns that POC into a deployable product:

- **FastAPI backend** (`platform/backend`) with a versioned `/api/v1` API:
  JWT auth, workspaces, knowledge bases, document ingestion, streaming chat
  with citations, agent-run tracing, retrieval playground, evaluations and
  analytics.
- **Next.js frontend** (`platform/frontend`) replacing Streamlit.
- **PostgreSQL + pgvector** as the default vector store and application
  database; **Redis + RQ** for background ingestion jobs.
- **Mock LLM provider by default** — the stack runs end-to-end with no
  paid LLM key. Azure OpenAI, OpenAI and Ollama are optional providers.
- **Original material preserved as-is** under `common/`, `apps/`, `infra/`,
  `notebooks/` (16 notebooks, 15 lessons), `data/` and `images/`.

> **Honest status (2026-12-03, verified at packaging):** Docker is **not**
> available in the build environment, so `docker-compose.yml` and the
> Dockerfiles were written but **not run here**. Everything else in this
> repo was verified against real code: backend pytest **51 passed**,
> frontend `tsc`/`eslint`/`next build` green, and a live smoke test of the
> assembled app (see
> [`IMPLEMENTATION_REPORT.md`](IMPLEMENTATION_REPORT.md)). The route
> reference is [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md), generated
> from the running app's OpenAPI schema. No screenshots exist for this
> build, and no benchmarks or deployment claims are made.

## V2 — Azure-first (2026-12-04)

V2 makes Azure a first-class deployment target instead of a preserved upstream path:

- **Azure Integrations page** (`/azure` in the frontend): per-service status for Azure OpenAI,
  Azure AI Search, Document Intelligence, Azure ML, Blob Storage, Key Vault, Azure SQL, Cosmos DB,
  Azure Monitor, Content Safety and Speech — enabled/configured/health/last-check/mode — plus a
  Local/Azure deployment profile indicator and an admin-only, non-secret settings form. All
  statuses come from the backend (`GET /api/v1/providers/azure-health`); when that endpoint is
  absent the page shows every service as Unknown instead of crashing.
- **Azure docs set** (`docs/AZURE_*.md`, `docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`): one doc
  per service with what is implemented vs not, source files, config vars, auth, tests, infra
  module and live-test status. Implemented in V2 (all live-test-not-performed, no subscription
  in the build env): Azure OpenAI (REST, api-version `2024-10-21`, retry + backoff), Azure AI
  Search (search + indexing + deletion + hybrid/semantic, `2024-07-01`), Document Intelligence
  (`azure_di` parser, `2024-11-30`), Azure ML endpoint scoring + embedding provider, Blob
  Storage provider, Key Vault resolution, Azure SQL read-only source, Cosmos DB adapters, and
  the Azure Monitor/OpenTelemetry exporter. Documentation only: Functions, App Service/AKS
  hosting, DevOps pipelines.
- **Deployment profiles:** Local (default), Dev min-cost, Prod App Service (**recommended**),
  Event-driven (Functions), AKS (optional), ML — see
  [`docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`](docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md) and
  [`docs/AZURE_DEPLOYMENT_GUIDE.md`](docs/AZURE_DEPLOYMENT_GUIDE.md).
- **Security fix:** 98 leaked SAS tokens redacted from `notebooks/*.ipynb` (98 → 0 `sig=`
  occurrences, verified). See [`docs/SECURITY.md`](docs/SECURITY.md).
- **Capability matrix:** [`AZURE_CAPABILITY_MATRIX.md`](AZURE_CAPABILITY_MATRIX.md) — the
  conservative per-service status table (nothing doc-only is marked implemented).
- **Live-test status: LIVE TEST NOT PERFORMED — no Azure subscription in this build
  environment.** No Azure resource was provisioned and no live Azure call was made. Do not
  provision automatically; every Azure step needs human approval.

## Features

| Area | What you get |
| --- | --- |
| Multi-agent chat | Supervisor router over DocSearch, SQL, CSV, Web and API agents, streamed over SSE with per-agent trace events |
| RAG | Chunk → embed → pgvector retrieve → **local heuristic reranker** → grounded answer with citations |
| Knowledge bases | Upload PDF / CSV / TXT / Markdown / JSON, background ingestion, per-document status |
| Workspaces & RBAC | Multi-tenant workspaces; owner / admin / member / viewer roles |
| Retrieval playground | Compare top-k, chunk size and reranker settings before changing defaults |
| Evaluations | Question/answer sets with retrieval hit-rate and groundedness scoring |
| Analytics | Per-workspace usage, latency and agent-routing breakdowns |
| Legacy compat | Original `/invoke`, `/batch`, `/stream` endpoints kept as **deprecated** shims |
| Notebooks | All 15 upstream lessons preserved under `notebooks/` |

## Architecture (short)

```
User ──► Next.js frontend (3000) ──► FastAPI backend (8000) ──► PostgreSQL + pgvector
                                        │  ├─ RQ worker (ingestion)
                                        │  └─ Redis (queue)
                                        └─► LLM providers: mock (default) | Azure OpenAI | OpenAI | Ollama
                                            └─► Optional: Azure AI Search, CosmosDB, Tavily web search
```

Full diagrams and component detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Tech stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2,
  RQ, pgvector, bcrypt + JWT (python-jose), httpx.
- **Frontend:** Next.js 14.2.18, React 18.3.1, Tailwind CSS 3.4.15,
  TypeScript 5.6.3 — **verified** in `platform/frontend/package.json`
  (scripts `dev`, `build`, `start`, `lint`, `typecheck`;
  `output: "standalone"` in `next.config.mjs`). Pages verified:
  login/register, dashboard, workspaces, knowledge bases, documents,
  chat, playground, agents, evaluation, analytics, settings, profile,
  admin.
- **Data:** PostgreSQL 16 + pgvector, Redis 7.
- **Infra:** Docker Compose for local/dev, Bicep under `infra/` preserved
  from upstream for Azure deployment.
- **Original stack (preserved):** LangChain / LangGraph supervisor,
  Azure AI Search, CosmosDB checkpointer — see
  [`docs/MIGRATION_GUIDE.md`](docs/MIGRATION_GUIDE.md).

## Prerequisites

- Docker + Docker Compose **or** Python 3.12 + Node.js 20 + PostgreSQL 16
  + Redis 7 for local (non-Docker) runs.
- No LLM API key is required: `LLM_PROVIDER=mock` is the default.
- Optional: Azure OpenAI / OpenAI key, Tavily key (web search),
  Azure AI Search + CosmosDB (upstream features, optional).

## Install

```bash
git clone <this-repo>
cd project
cp .env.example .env        # then edit: set SECRET_KEY, DATABASE_URL, etc.
```

See [`.env.example`](.env.example) — it contains placeholder values only,
never real credentials.

## Environment setup

| Variable | Purpose | Default |
| --- | --- | --- |
| `SECRET_KEY` | JWT signing key | **must change** — generate with `openssl rand -hex 32` |
| `DATABASE_URL` | PostgreSQL DSN | `postgresql+psycopg://rag:rag@localhost:5432/ragstudio` |
| `REDIS_URL` | Redis DSN | `redis://localhost:6379/0` |
| `LLM_PROVIDER` | `mock` \| `azure_openai` \| `openai` \| `ollama` | `mock` |
| `AZURE_OPENAI_*` / `OPENAI_API_KEY` / `OLLAMA_*` | Optional provider credentials | empty |
| `TAVILY_API_KEY` | Web-search agent (optional) | empty |
| `AZURE_SEARCH_*`, `AZURE_COSMOSDB_*` | Optional upstream services | empty |

Full list with comments: [`.env.example`](.env.example).

## Running

### Docker Compose (recommended — not run in this build environment)

```bash
make up        # or: docker compose up --build -d
make migrate   # apply Alembic migrations
```

- Frontend: http://localhost:3000
- Backend API docs: http://localhost:8000/docs
- Health: http://localhost:8000/health

### Local (without Docker)

```bash
# Backend
cd platform/backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000

# Frontend
cd platform/frontend
npm install
npm run dev        # http://localhost:3000
```

Detailed steps: [`docs/LOCAL_DEVELOPMENT.md`](docs/LOCAL_DEVELOPMENT.md).

### Azure (V2 — target procedure, not yet run)

App Service is the recommended host; AKS is optional. Full procedure, profiles and cost
guidance: [`docs/AZURE_DEPLOYMENT_GUIDE.md`](docs/AZURE_DEPLOYMENT_GUIDE.md) and
[`docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`](docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md).
Prerequisites: Azure CLI (`az login`), a subscription, and the V2 Bicep review by the infra
work. **Do not provision automatically — no Azure deploy has been performed from this build
(no subscription in the build environment).** After any deploy, verify at the `/azure` page in
the frontend and run the smoke test (register → workspace → KB → upload → chat with citation).

## Tests

```bash
make backend-test    # pytest in platform/backend
make frontend-check  # typecheck + lint in platform/frontend
```

Test strategy and what is/isn't covered:
[`docs/TESTING.md`](docs/TESTING.md). Verified in this build: backend
pytest **51 passed**, frontend `tsc`/`eslint`/`next build` green, live
smoke test passed (see [`IMPLEMENTATION_REPORT.md`](IMPLEMENTATION_REPORT.md)).

## Deployment

- Compose topology and production checklist:
  [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).
- Azure (recommended: App Service; optional: AKS):
  [`docs/AZURE_DEPLOYMENT_GUIDE.md`](docs/AZURE_DEPLOYMENT_GUIDE.md),
  [`docs/AZURE_APP_SERVICE.md`](docs/AZURE_APP_SERVICE.md),
  [`docs/AZURE_AKS.md`](docs/AZURE_AKS.md), cost profiles in
  [`docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`](docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md).
  Upstream Bicep preserved under [`infra/`](infra/) — not V2-validated; see
  [`docs/MIGRATION_GUIDE.md`](docs/MIGRATION_GUIDE.md).

## API docs

- Interactive docs (when the backend runs): `/docs` (OpenAPI/Swagger).
- Written reference: [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md) —
  every `/api/v1` route plus the deprecated legacy endpoints.

## Documentation map

| Doc | Contents |
| --- | --- |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System diagram, components, data flow |
| [`docs/AI_ENGINEERING_DECISIONS.md`](docs/AI_ENGINEERING_DECISIONS.md) | Why mock-first, pgvector default, heuristic reranker, etc. |
| [`docs/AGENT_ORCHESTRATION.md`](docs/AGENT_ORCHESTRATION.md) | Supervisor routing, agents, tracing |
| [`docs/RAG_PIPELINE.md`](docs/RAG_PIPELINE.md) | Ingestion + retrieval, chunking, reranking |
| [`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md) | ER diagram, tables, indexes |
| [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md) | Full route reference with examples |
| [`docs/LOCAL_DEVELOPMENT.md`](docs/LOCAL_DEVELOPMENT.md) | Dev setup, migrations, debugging |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Compose + production + Azure notes |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Threat model, auth, validation, secrets |
| [`docs/TESTING.md`](docs/TESTING.md) | Test strategy, what to run |
| [`docs/MIGRATION_GUIDE.md`](docs/MIGRATION_GUIDE.md) | Upstream → this edition, preserved vs replaced |
| [`docs/PROJECT_CHANGELOG.md`](docs/PROJECT_CHANGELOG.md) | v2.1.0 (2026-12-04, Azure-first) + v2.0.0 (2026-12-03) + v1 upstream baseline |
| [`AZURE_CAPABILITY_MATRIX.md`](AZURE_CAPABILITY_MATRIX.md) | Per-service Azure integration status (conservative) |
| [`docs/AZURE_ARCHITECTURE.md`](docs/AZURE_ARCHITECTURE.md) | Azure topology, profiles, auth |
| [`docs/AZURE_OPENAI.md`](docs/AZURE_OPENAI.md) | Azure OpenAI provider (REST, api-version 2024-10-21) |
| [`docs/AZURE_AI_SEARCH.md`](docs/AZURE_AI_SEARCH.md) | Azure AI Search (search only, 2024-07-01) |
| [`docs/AZURE_DOCUMENT_INTELLIGENCE.md`](docs/AZURE_DOCUMENT_INTELLIGENCE.md) | Document Intelligence (documentation only) |
| [`docs/AZURE_MACHINE_LEARNING.md`](docs/AZURE_MACHINE_LEARNING.md) | Azure ML (documentation only) |
| [`docs/AZURE_APP_SERVICE.md`](docs/AZURE_APP_SERVICE.md) | App Service hosting (recommended) |
| [`docs/AZURE_FUNCTIONS.md`](docs/AZURE_FUNCTIONS.md) | Functions event-driven ingestion (documentation only) |
| [`docs/AZURE_AKS.md`](docs/AZURE_AKS.md) | AKS hosting (optional) |
| [`docs/AZURE_STORAGE.md`](docs/AZURE_STORAGE.md) | Blob Storage (documentation only) |
| [`docs/AZURE_KEY_VAULT.md`](docs/AZURE_KEY_VAULT.md) | Key Vault (documentation only) |
| [`docs/AZURE_DATA_SERVICES.md`](docs/AZURE_DATA_SERVICES.md) | Cosmos DB, Azure SQL, managed Postgres/Redis |
| [`docs/AZURE_DEVOPS.md`](docs/AZURE_DEVOPS.md) | Azure DevOps pipelines (documentation only) |
| [`docs/AZURE_MONITORING.md`](docs/AZURE_MONITORING.md) | Azure Monitor / Application Insights (documentation only) |
| [`docs/AZURE_DEPLOYMENT_GUIDE.md`](docs/AZURE_DEPLOYMENT_GUIDE.md) | Azure deploy procedures + profiles |
| [`docs/AZURE_SECURITY_AND_RBAC.md`](docs/AZURE_SECURITY_AND_RBAC.md) | Azure security posture + RBAC targets |
| [`docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`](docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md) | Cost profiles (Dev / Prod / Functions / AKS / ML) |

## Original attribution & license

Original repository: `pablomarin/RAG-Agents-Accelerator`, MIT License,
Copyright (c) Microsoft Corporation. The full license text is in
[`LICENSE.txt`](LICENSE.txt) and must be included in all copies or
substantial portions of the software, per the license terms. The upstream
README is preserved verbatim at [`docs/ORIGINAL_README.md`](docs/ORIGINAL_README.md).
Changes made in this edition are listed in
[`docs/PROJECT_CHANGELOG.md`](docs/PROJECT_CHANGELOG.md) and
[`docs/MIGRATION_GUIDE.md`](docs/MIGRATION_GUIDE.md).

## Limitations (read before deploying)

- **Docker was not run here.** Compose files and Dockerfiles are written
  from the contract, not from a verified run. Expect a first-run pass on a
  machine with Docker before trusting them.
- **Mock provider is the default.** Without a real LLM key, answers are
  deterministic mock text grounded in retrieved chunks — useful for
  exercising the pipeline, not for production quality.
- **The reranker is a local heuristic** (lexical overlap / BM25-style
  scoring), not a cross-encoder. It improves ordering; it does not do
  neural relevance judgement.
- **Web search needs a Tavily key.** Without it the Web agent is disabled
  and the supervisor will not route web queries to it.
- **Azure AI Search and CosmosDB are optional.** Default retrieval is
  pgvector; default conversation persistence is PostgreSQL. The upstream
  CosmosDB checkpointer code is preserved under `common/` but is not the
  default path.
- **SQL agent is read-only by design.** Only `SELECT`/`WITH` queries are
  allowed; see [`docs/SECURITY.md`](docs/SECURITY.md).
- **No screenshots** exist for this build; none are included.
- **Notebooks are preserved as-is** from upstream and still reference
  Azure services and `credentials.env` — they are learning material, not
  part of the deployed platform.
- **V2 Azure live testing was not performed.** No Azure subscription exists
  in the build environment, so no Azure resource was provisioned and no live
  Azure call was made. The Azure integrations listed above are implemented code
  exercised against mocks only; Functions, App Service/AKS hosting and DevOps
  pipelines are documentation only in V2. See
  [`AZURE_CAPABILITY_MATRIX.md`](AZURE_CAPABILITY_MATRIX.md).
