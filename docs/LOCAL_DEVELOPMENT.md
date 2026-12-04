# Local Development

> Verified 2026-12-03 at packaging against the built code: paths and
> commands below match the real repository layout. Backend tests
> (51 passed) and the live smoke test were run from these paths.

## Prerequisites

- Python 3.12, Node.js 20, PostgreSQL 16 (+ pgvector extension),
  Redis 7 — **or** Docker + Docker Compose (recommended; see
  [`DEPLOYMENT.md`](DEPLOYMENT.md)).
- No LLM key required (`LLM_PROVIDER=mock`).

## Quick start (Docker)

```bash
cp .env.example .env
# Edit .env: set SECRET_KEY (openssl rand -hex 32). Everything else has working defaults.
make up        # builds + starts postgres, redis, backend, worker, frontend
make migrate   # alembic upgrade head
```

- Frontend: http://localhost:3000
- API docs: http://localhost:8000/docs
- Health: http://localhost:8000/health

**Not verified here:** Docker is not installed in the build environment,
so `make up` was not run here. First run on a Docker machine may surface
issues — check `make logs` and `docker compose config` first.

## Quick start (no Docker)

```bash
# 1. Services — start Postgres (with pgvector) and Redis locally.
#    On Debian/Ubuntu: apt install postgresql-16-pgvector redis-server,
#    or use the compose file for just the data services:
docker compose up -d postgres redis

# 2. Backend
cd platform/backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp ../../.env.example ../../.env   # or copy to platform/backend/.env — see note below
alembic upgrade head
uvicorn app.main:app --reload --port 8000

# 3. Frontend (new terminal)
cd platform/frontend
npm install
npm run dev    # http://localhost:3000
```

**Env file location:** the backend reads `.env` from the project root
(first) and falls back to `platform/backend/.env`. Keep a single copy at
the project root to avoid drift.

## Project layout (new platform)

```
platform/
  backend/            # FastAPI app
    app/
      main.py         # FastAPI app, mounts /api/v1 routers + legacy shims, creates missing tables on startup
      config.py       # pydantic-settings (env-based, no hardcoded secrets)
      database.py     # SQLAlchemy engine/session (SQLite dev, Postgres+pgvector)
      models.py       # 17 models (users, workspaces, KBs, documents, chunks, ...)
      security.py     # bcrypt + JWT
      deps.py         # auth + RBAC dependencies
      schemas.py      # Pydantic v2 request/response models
      routers/        # auth, users, workspaces, knowledge_bases, documents, ingestion, chat, agent_runs, retrieval, evaluations, analytics, providers
      services/       # chunking, extraction, providers (mock/azure-openai/openai/ollama), vectorstore, retrieval, sql_safety, csv_agent, evaluation, analytics
      agents/         # LangGraph supervisor + document/SQL/CSV/research/API/verification agents
      worker.py       # RQ ingestion jobs (+ run_worker.py entrypoint)
    alembic/          # migrations (0001_initial creates all tables)
    requirements.txt  # pinned, verified versions
    Dockerfile
    tests/            # pytest, 12 files, 51 tests — see TESTING.md
  worker/             # RQ worker entrypoint (copy of backend worker jobs)
  frontend/           # Next.js 14 App Router (TypeScript, Tailwind)
    app/              # routes: login, workspaces, knowledge bases, chat, ...
    components/
    lib/              # API client, SSE handling, auth
    Dockerfile
```

Preserved upstream code lives outside `platform/`: `common/`,
`apps/`, `infra/`, `notebooks/`, `data/`, `images/`. Do not edit those
to fix platform behaviour — see [`MIGRATION_GUIDE.md`](MIGRATION_GUIDE.md).

## Migrations

```bash
cd platform/backend
alembic upgrade head                 # apply
alembic revision --autogenerate -m "add foo"   # or: make migrate-new MSG="add foo"
alembic downgrade -1                 # roll back one (dev only)
```

Rules: every schema change is a migration; never hand-edit a deployed
database. Changing `EMBEDDING_DIMENSIONS` requires a migration **and**
re-ingestion of every knowledge base (the vector column is dropped and
re-created).

## Running tests

```bash
make backend-test     # cd platform/backend && python -m pytest -q
make frontend-check   # cd platform/frontend && npm run typecheck && npm run lint
```

See [`TESTING.md`](TESTING.md) for what is covered and how to add tests.
Verified in this build: backend pytest 51 passed; frontend typecheck,
lint and build green; live smoke test passed.

## Debugging

| Symptom | Check |
| --- | --- |
| Backend won't start | `DATABASE_URL`/`REDIS_URL` reachable? `python -c "import app.main"` from `platform/backend` |
| `pgvector` errors | Extension created? Migration applied? (`SELECT * FROM pg_extension;`) |
| Uploads stuck `queued` | Is the `worker` service running? Redis reachable? `rq info --url $REDIS_URL` |
| Chat returns mock text | Expected — `LLM_PROVIDER=mock` is the default. Set a real provider in `.env` and restart |
| Web agent never routes | `TAVILY_API_KEY` empty → agent disabled by design |
| CORS errors in browser | `CORS_ORIGINS` in `.env` must include the frontend origin |
| 401 on every call | Access token expired (60 min default) — refresh or log in again |

Logs: backend logs to stdout (structured, `LOG_LEVEL`); never log
tokens, keys or passwords — see [`SECURITY.md`](SECURITY.md#logging).

## Working with the notebooks

The 16 upstream notebooks under `notebooks/` are preserved learning
material. They expect Azure services and `credentials.env`, which is
**excluded** from this repo for security reasons (see
[`SECURITY.md`](SECURITY.md)). Run them only in an environment where
you have your own Azure credentials; they are not part of the platform
and nothing in `platform/` depends on them.

## V2 — Azure services in local development

V2 adds Azure integrations that can be exercised locally without a subscription (mocked) or with
one (real). The per-service status lives on the frontend Azure Integrations page
(`http://localhost:3000/azure`), backed by `GET /api/v1/providers/azure-health`.

- **No subscription needed:** leave `LLM_PROVIDER=mock`. The Azure page shows the services as
  Unconfigured/Unknown — that is the expected local state, not an error.
- **With a subscription:** set the `AZURE_*` variables in `.env` (see `.env.example`):
  `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_CHAT_DEPLOYMENT`,
  `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` for chat/embeddings (`LLM_PROVIDER=azure_openai`);
  `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_KEY`, `AZURE_SEARCH_INDEX` for vector search
  (search + indexing + deletion implemented; the index itself must already exist);
  `AZURE_COSMOSDB_*` for the LangGraph checkpointer; `DOCUMENT_PARSER=azure_di` plus
  `AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT` / `AZURE_DOCUMENT_INTELLIGENCE_KEY` for scanned-PDF
  extraction. Restart the backend after changing them.
- **API versions (V2, verified defaults in `platform/backend/app/config.py`):** Azure OpenAI
  `2024-10-21`, Azure AI Search REST `2024-07-01`, Document Intelligence `2024-11-30`.
- **Check status from the terminal:**

```bash
curl -s http://localhost:8000/api/v1/providers | python -m json.tool
curl -s http://localhost:8000/api/v1/providers/azure-health | python -m json.tool
# The health endpoint exists in the V2 backend (routers/providers.py) and returns
# {deployment_profile, services}. If it ever 404s, the frontend shows Unknown for
# every service instead of crashing.
```

- **Settings form:** admins can edit non-secret provider metadata (deployment names, active
  provider) on the `/azure` page. It calls `PUT /api/v1/providers/settings`, which applies
  session-only in-memory overrides — never persisted, never a secret. If the backend ignores a
  key, the response lists it under `ignored_keys`.
- **Never put real keys in a file that is committed.** Use `.env` (git-ignored) locally and Key
  Vault in Azure. The SAS token incident (98 tokens redacted from `notebooks/*.ipynb` in V2)
  is documented in `docs/SECURITY.md`.
