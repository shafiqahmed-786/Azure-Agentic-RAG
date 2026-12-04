# Project Changelog

## [2.1.0] — 2026-12-04 — Azure-first (V2)

> **LIVE TEST NOT PERFORMED — no Azure subscription in this build environment.** No Azure
> resource was provisioned and no live Azure call was made. Azure statuses below are code-level
> (verified against files in this repo) or documentation-only, and the capability matrix
> (`AZURE_CAPABILITY_MATRIX.md`) is the conservative record. V2 work was split across subagents;
> the coordinator owns the full-suite run and packaging (see `IMPLEMENTATION_PROGRESS.md`).

### Added

- Frontend Azure Integrations page (`platform/frontend/src/app/(app)/azure/page.tsx`, nav link
  "Azure Integrations"): per-service cards for Azure OpenAI, Azure AI Search, Document
  Intelligence, Azure ML, Blob Storage, Key Vault, Azure SQL, Cosmos DB and Azure Monitor
  (enabled/configured/health/last-check/mode/safe error), Local/Azure profile indicator, and an
  admin-only non-secret settings form (`PUT /api/v1/providers/settings`, session-only). Degrades
  to Unknown for every service if `GET /api/v1/providers/azure-health` is absent (404) — never
  crashes. Frontend checks green 2026-12-04: `tsc --noEmit` clean, ESLint clean,
  `npm run build` green (`/azure` 10 kB, 113 kB first load, 11 service cards).
- Azure docs set (16 files in `docs/`): `AZURE_ARCHITECTURE.md`, `AZURE_OPENAI.md`,
  `AZURE_AI_SEARCH.md`, `AZURE_DOCUMENT_INTELLIGENCE.md`, `AZURE_MACHINE_LEARNING.md`,
  `AZURE_APP_SERVICE.md`, `AZURE_FUNCTIONS.md`, `AZURE_AKS.md`, `AZURE_STORAGE.md`,
  `AZURE_KEY_VAULT.md`, `AZURE_DATA_SERVICES.md`, `AZURE_DEVOPS.md`, `AZURE_MONITORING.md`,
  `AZURE_DEPLOYMENT_GUIDE.md`, `AZURE_SECURITY_AND_RBAC.md`,
  `CLOUD_COST_AND_DEPLOYMENT_PROFILES.md` — each with implemented-vs-not, source files, config
  vars, auth, operations, tests, infra module, live-test status, limitations and exact commands.
  Mermaid diagrams: overall Azure architecture, orchestration, ingestion, Functions event flow,
  hybrid retrieval, identity/Key Vault, DevOps pipeline, observability.
- `AZURE_CAPABILITY_MATRIX.md` (project root): conservative per-service status table.
- Deployment profiles documented (Local / Dev min-cost / Prod App Service recommended /
  Event-driven / AKS optional / ML) with cost-aware choices and "do not provision automatically"
  warnings.
- `platform/` naming decision recorded (keep `platform/` — plain directory, no stdlib shadowing;
  see `docs/AI_ENGINEERING_DECISIONS.md` §12).

### Changed

- `README.md`: V2 Azure-first section, Azure quickstart (local + Azure), corrected
  `LLM_PROVIDER` value (`azure_openai`, was `azure-openai`), doc map extended with the Azure set.
- `docs/ARCHITECTURE.md`: Azure topology + Local/Azure modes section.
- `docs/AI_ENGINEERING_DECISIONS.md`: decisions 11–14 (provider abstraction over REST, `platform/`
  naming, REST vs SDK, mock-first testing with gated live tests).
- `docs/LOCAL_DEVELOPMENT.md`, `docs/DEPLOYMENT.md` (App Service recommended, AKS optional),
  `docs/TESTING.md` (mocked Azure tests, gated live tests): V2 sections added.
- `docs/SECURITY.md`: SAS token incident section added (see Security).

### Security

- **SAS token redaction (V2 security fix): 98 → 0.** `grep -o "sig=" notebooks/*.ipynb` returned
  **98** (03-Quering-AOpenAI 69, 06-First-RAG 17, 12-Smart_Agent 11, 15-FastAPI-API 1) — all the
  same SAS token on `blobstoragefkvar3zbfnzai.blob.core.windows.net` in saved notebook outputs.
  Redacted to 98 `<SAS_TOKEN_REDACTED>` placeholders with a delimiter-safe regex (an earlier
  pass had broken markdown links; restored from upstream and re-run). Verified 2026-12-04:
  **0 `sig=` occurrences, 0 `sv=`/`se=` remnants**, blob URLs preserved (119/119 in 03, 16/16 in
  06, 11/11 in 12, 1/1 in 15), all 16 notebooks validate with `nbformat.read`, cell counts
  unchanged. The token itself must still be treated as compromised — rotate it in Azure if it
  was ever real. Full detail in `docs/SECURITY.md` and `IMPLEMENTATION_PROGRESS.md`.

### Not implemented in V2 (honest list)

- `GET /api/v1/providers/azure-health` backend endpoint: **implemented and verified present**
  in `platform/backend/app/routers/providers.py` (returns `{deployment_profile, services}`) —
  but never exercised against a live backend in this build; the frontend still degrades to
  Unknown if it 404s.
- Azure Functions ingestion triggers, App Service/AKS hosting, DevOps pipelines:
  documentation only, no backend adapter / deployment.
- Azure AI Search index creation / schema management: the index must already exist.
- Azure ML prompt flow / evaluation jobs; chat over an ML endpoint (embeddings only).
- No Azure deployment has been performed; upstream Bicep is not V2-validated; `.azure-pipelines/`
  is empty (no pipeline defined).

## Unverified at build time

The backend (`platform/backend`) had not landed when this changelog was
written, and Docker is not installed in this build environment. The
following were **not** verified and must be checked before any release
claim:

- `platform/backend` files: `app/main.py`, `app/api/v1/*`,
  `app/services/*`, `app/agents/*`, `app/rag/*`, `app/providers/*`,
  `app/db/*`, `app/core/*`, `app/workers/*`, `alembic/` migrations,
  `requirements.txt`, `tests/` — **none existed at build time** (only a
  minimal placeholder `Dockerfile` created by the docs/infra builder).
- `docker-compose.yml`, `platform/backend/Dockerfile` — written, **not
  run** (no Docker). The frontend Dockerfile is the frontend agent's
  own multi-stage build (verified present, not run).
- No backend test suite has been run; no test counts, coverage, latency
  or retrieval-quality numbers exist for this edition. None are claimed.
- No screenshots exist for this build.
- API route shapes, SSE event names, table/column names and env-var
  names in the docs are the **build contract**; where the frontend pins
  a shape, the frontend governs (see `API_REFERENCE.md`); otherwise
  the running backend's OpenAPI docs (`/docs`) are authoritative if
  they disagree.

### Verified at build time — frontend (2026-12-03)

The frontend landed during this build and was read directly:
`platform/frontend/package.json` (Next.js 14.2.18, React 18.3.1,
Tailwind 3.4.15, TypeScript 5.6.3; scripts `dev`/`build`/`start`/
`lint`/`typecheck`), `next.config.mjs` (`output: "standalone"`),
`src/lib/api.ts` (Bearer auth, `{detail}` error envelope, 401 refresh,
`streamChat` SSE parser), `src/lib/types.ts` (all response shapes),
pages (login, register, dashboard, workspaces, knowledge bases,
documents, chat, playground, agents, evaluation, analytics, settings,
profile, admin) and components (incl. `ChatMessage`, `CitationChip`,
`AgentTimeline`, `UploadDropzone`). The frontend's expected API shapes
were folded into `API_REFERENCE.md` and the docs that cite them. The
frontend was **not** built or run here (no `npm run build` executed);
`node_modules/` was already present in the delivered tree.

## [2.0.0] — 2026-12-03 — Enterprise Edition

First release of the Enterprise Edition rebuild.

### Added

- New FastAPI backend (`platform/backend`, contract): versioned
  `/api/v1` API — JWT auth, workspaces + RBAC, knowledge bases,
  document upload + async ingestion (RQ), streaming chat with
  citations (SSE events `agent_start`/`agent_end`/`token`/`citation`/
  `done`/`error`), conversations, agent-run tracing, retrieval +
  playground, evaluations, analytics, providers, health.
- New Next.js frontend (`platform/frontend`, contract) replacing
  Streamlit: auth, workspaces, KB manager, streaming chat with trace
  panel and citations, retrieval playground, evaluations, analytics.
- PostgreSQL 16 + pgvector as the default vector store and application
  database; Redis 7 + RQ for background ingestion.
- Mock LLM provider as the default (`LLM_PROVIDER=mock`) so the stack
  runs with no paid keys; Azure OpenAI / OpenAI-compatible / Ollama
  adapters implemented (env-configured; untested against live services —
  no credentials were available).
- Local heuristic reranker (lexical/BM25-style — explicitly not a
  cross-encoder).
- Docker Compose topology (postgres, redis, backend, worker, frontend)
  + backend/frontend Dockerfiles + Makefile targets
  (`up`, `down`, `build`, `backend-test`, `frontend-check`, `migrate`,
  `lint`, `clean`).
- Documentation set: `README.md`, `docs/ARCHITECTURE.md`,
  `docs/AI_ENGINEERING_DECISIONS.md`, `docs/AGENT_ORCHESTRATION.md`,
  `docs/RAG_PIPELINE.md`, `docs/DATABASE_SCHEMA.md`,
  `docs/API_REFERENCE.md`, `docs/LOCAL_DEVELOPMENT.md`,
  `docs/DEPLOYMENT.md`, `docs/SECURITY.md`, `docs/TESTING.md`,
  `docs/MIGRATION_GUIDE.md`, this changelog.
- `.env.example` (placeholders only), root `.gitignore` (merged from
  upstream `.gitignore.upstream`, preserved), root `SECURITY.md`.

### Changed

- Legacy FastAPI endpoints `/invoke`, `/batch`, `/stream` kept as
  **deprecated**, authenticated shims over the v1 chat service.
- CORS: allow-list from `CORS_ORIGINS` (upstream allowed `*`).
- Conversation persistence: PostgreSQL by default (CosmosDB
  checkpointer optional, preserved).
- Retrieval: pgvector by default (Azure AI Search optional).

### Security

- Upstream `credentials.env` (2,313 bytes, live Azure keys incl.
  `AZURE_OPENAI_API_KEY`, `AZURE_SEARCH_KEY`, `AZURE_COSMOSDB_KEY`,
  `SQL_SERVER_PASSWORD`, `SERPAPI_KEY`,
  `BOT_SERVICE_DIRECT_LINE_SECRET`) **excluded** from the project;
  values not reproduced anywhere. Rotate those keys.
- SQL agent constrained to read-only statements; SSRF guards on
  outbound fetches; upload type/size validation; JWT + bcrypt auth;
  secrets never in logs or responses.

### Removed / excluded

- `temp_audio_play.wav` (370 KB generated audio), three stale
  generated bundles (`apps/backend/botservice/backend.zip`,
  `apps/backend/fastapi/backend.zip`, `apps/frontend/frontend.zip`),
  duplicate `data/all-states-history.csv.1`.

## [1.0.0] — upstream baseline (v1)

The upstream workshop accelerator as preserved in this repo:

- `pablomarin/RAG-Agents-Accelerator`, MIT License, Copyright (c)
  Microsoft Corporation.
- 16 notebook files at root covering 15 lessons: 01 Load Data, 02 CSV,
  03 Querying AOAI, 04 Complex Docs, 05 Memory, 06 First RAG,
  07 Tabular QA, 08 SQL QA, 09 BingChatClone + 09 WebSearch, 10 API
  Search, 11 Multimodality, 12 Smart Agent, 13 Building Apps,
  14 BotService, 15 FastAPI.
- Stack: LangChain/LangGraph supervisor + DocSearch/SQL/CSV/Web/API
  agents, Azure AI Search, Azure OpenAI, CosmosDB checkpointer, FastAPI
  legacy endpoints `/invoke` / `/batch` / `/stream`, Streamlit
  frontend, Bicep infra.
- Original README preserved verbatim at `docs/ORIGINAL_README.md`.
