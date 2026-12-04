# Implementation Report — Agentic RAG Studio, Enterprise Azure Edition (V2)

**Date:** 2026-12-04 (V2; V1 was 2026-12-03)
**Source repository:** https://github.com/pablomarin/RAG-Agents-Accelerator
(cloned `--depth 1`, 2026-12-02; 226 MB, 119 files including `.git`)
**Deliverable:** `Agentic-RAG-Studio-Enterprise-Edition.zip` (V2, overwrites the V1 file of the same name;
V1 backup preserved at `backups/Agentic-RAG-Studio-Enterprise-Edition-v1.zip`, SHA256 `2c028fe74e623f149fac7cab8d47e2b04d0533d53acd7516be01ef59b63c404a`)
**Built for:** Shafiq

## 1. Summary of V2 changes

V1 (2026-12-03) turned the upstream workshop into a multi-tenant SaaS-style platform
(FastAPI + JWT/RBAC workspaces, LangGraph supervisor + 7 agents, hybrid retrieval, RQ worker,
Next.js 14 frontend, Docker Compose, 51 backend tests). V2 keeps all of that and adds:

1. **Security fix (first priority):** the 98 Azure SAS signatures embedded in saved notebook
   outputs are removed (98 → 0, verified — see §6).
2. **Real Azure adapters** integrated with the existing provider/vector-store/parser/storage
   abstractions — Azure OpenAI (streaming, retry, usage/cost), Azure AI Search (full CRUD +
   hybrid), Azure Document Intelligence, Azure ML, Blob Storage, Key Vault, Azure SQL,
   Cosmos DB, Content Safety, Speech, Azure Monitor/OpenTelemetry with redaction.
3. **Azure hosting + event-driven:** App Service Bicep, Azure Functions (Python v2, reusing
   the ingestion services), AKS as an optional Bicep profile (no manifests — see §8).
4. **Infrastructure as code:** modular Bicep under `infra/azure/` (16 modules, 5 profiles).
5. **Azure DevOps CI/CD:** `.azure-pipelines/` (CI + CD Dev → Staging → Production).
6. **Frontend:** Azure Integrations page (`/azure`) backed by a real health endpoint.
7. **Docs:** 16 new Azure docs + updated V1 docs, `AZURE_CAPABILITY_MATRIX.md`,
   `SECURITY_SCAN_REPORT.md`, reusable secret scanner, updated Windows checklist.
8. **Tests:** backend suite grows 51 → **109 passed** (58 new Azure tests, mocked).

## 2. Architecture preserved (V1)

| Area | V1 (preserved in V2) |
| --- | --- |
| Frontend | Next.js 14 App Router + TypeScript + Tailwind + React Query + Recharts (`platform/frontend`, 13 pages + new `/azure`) |
| Backend | Versioned FastAPI `/api/v1` (40+ paths), JWT auth, RBAC, workspaces (`platform/backend`) |
| Agents | LangGraph supervisor + 7 agents (Document, SQL, CSV, Research, API, Verification) + deterministic fallback router |
| Retrieval | pgvector (default) + Azure AI Search (optional) + in-memory cosine; dense + BM25 + RRF hybrid, thresholds, dedup, context compression, playground compare |
| Storage | PostgreSQL (+ pgvector) via SQLAlchemy 2 + Alembic; CosmosDB checkpointer kept as an optional lazy adapter |
| Ingestion | Background RQ/Redis worker with job lifecycle (`queued → processing → indexed/failed`), re-index, versioning |
| Evaluation | Deterministic offline metrics (faithfulness, answer relevancy, context precision/recall, citation coverage, latency, token/cost estimate) + datasets/runs/results API |
| Auth / tenancy | bcrypt + JWT access/refresh, workspaces, Owner/Admin/Member/Viewer RBAC, workspace isolation enforced at API + DB level |
| Infra | Docker Compose (postgres:16-pgvector, redis, backend, worker, frontend) + Dockerfiles + Makefile + `.env.example` |
| Originals | All 15 notebooks (16 `.ipynb` files), datasets, `common/`, `apps/`, `infra/` (legacy Bicep preserved), MIT license |

## 3. New Azure architecture (V2)

```
browser ──► Next.js 14 frontend (:3000, incl. /azure integrations page)
                │  REST + SSE, Bearer <redacted>
                ▼
FastAPI backend (:8000) ──► PostgreSQL 16 + pgvector (default)
   │  /api/v1 + GET /api/v1/providers/azure-health (11 services)
   ├─► LangGraph supervisor graph (7 agents, 8-step budget, tracing)
   ├─► Providers: mock / azure_openai / openai / ollama / azure_ml (embeddings)
   ├─► Vector stores: in-memory / pgvector / Azure AI Search (VECTOR_STORE)
   ├─► Parsers: local PDF/DOCX/text | Azure Document Intelligence (DOCUMENT_PARSER)
   ├─► Storage: local filesystem | Azure Blob (STORAGE_PROVIDER, Entra ID)
   ├─► Secrets: env vars first, Azure Key Vault fallback (TTL cache)
   ├─► Telemetry: OpenTelemetry → Azure Monitor (only when configured), redacted
   └─► RQ worker (local) ──► Redis
Azure (optional, config-gated):
   App Service (frontend + backend containers, ACR, slots) · Functions
   (blob/Service Bus → ingestion) · Service Bus · Key Vault · AI Search ·
   Azure OpenAI · Document Intelligence · Azure ML · Blob Storage ·
   Azure SQL · Cosmos DB · App Insights / Log Analytics · AKS (optional)
```

Key V2 files: `platform/backend/app/services/{providers,vectorstore,parsers,storage,
keyvault,azure_ml,azure_sql,cosmos,content_safety,speech,telemetry}.py`,
`platform/backend/app/routers/providers.py` (`/azure-health`),
`platform/functions/function_app.py`, `infra/azure/main.bicep` + 16 modules,
`.azure-pipelines/`, `scripts/security/scan_secrets.py`, `docs/AZURE_*.md` (16),
`AZURE_CAPABILITY_MATRIX.md`, `SECURITY_SCAN_REPORT.md`.

`platform/` naming decision: the directory is **kept**. It is a plain directory, not a
Python package; the backend runs from `platform/backend` with `app.*` imports and no code
does `import platform`, so there is no stdlib shadowing. Documented in
`IMPLEMENTATION_PROGRESS.md` and `docs/AI_ENGINEERING_DECISIONS.md` instead of a
disruptive rename.

## 4. Features implemented in V2

- **Azure OpenAI:** chat + SSE streaming, embeddings with usage, structured outputs
  (`response_format`) + tool/function calling passthrough, separate chat/embedding
  deployments, configurable api-version (default `2024-10-21`), retry + exponential
  backoff on 429/5xx (max 3, `Retry-After` honoured), token usage + estimated cost,
  timeouts, `health_check()`. REST via httpx (deliberate: avoids openai-SDK version risk).
- **Azure AI Search:** index create/manage + schema, keyword/dense/hybrid search, semantic
  ranking when configured, metadata filtering, pagination, scoring, doc update/delete,
  health. Tenant (workspace) filters enforced server-side from the `filters` argument.
- **Document Intelligence:** `DocumentParser` interface + local PDF/DOCX/text parsers +
  Azure DI parser (`prebuilt-layout`, async poll, paragraphs/tables/page citations),
  fallback to local on failure, same chunking/embedding pipeline.
- **Azure ML:** workspace config, MLflow-style model metadata, job submit/status (ARM REST,
  Entra), managed online endpoint inference (embeddings/rerank/classification via
  `MLEndpointEmbeddingProvider`), version tracking, health. Sample demonstrator: 20-row
  dataset + job definition (`azure_ml_demo.py`, `data/azure_ml_demo_job.json`) — labelled
  demo only, no trained model/endpoint claimed.
- **Blob Storage:** local + Azure Blob abstraction, workspace-scoped paths, Entra ID default,
  15-min read-only user-delegation SAS helper; methods return opaque ids only — never
  signed URLs in citations/history/logs.
- **Key Vault:** secret retrieval + 300 s TTL cache, managed identity, env-first fallback,
  startup validation, graceful local fallback.
- **Azure SQL:** read-only SQL Agent data source (existing `sql_safety` validation,
  allowlist, timeout, row limit, audit log). **Cosmos DB:** optional adapter for LangGraph
  checkpoints + conversation metadata mirror; Postgres remains the system of record — no
  chunk/document duplication.
- **Content Safety / Speech:** optional, disabled by default; Content Safety pre-checks chat
  only when `CONTENT_SAFETY_ENABLED` + configured; Speech STT/TTS via REST.
- **Monitor:** OpenTelemetry (FastAPI, agents, LLM, retrieval, ingestion, workers, Functions),
  correlation IDs, `redact()` (strips doc contents, passwords, keys, tokens, prompt bodies),
  Azure Monitor exporter only when `APPLICATIONINSIGHTS_CONNECTION_STRING` is set.
  Dashboards/alerts are documented in `docs/AZURE_MONITORING.md`, not provisioned as code.
- **Functions:** Python v2 `function_app.py` (blob + Service Bus triggers, idempotency via
  etag/message-id dedupe, correlation IDs, retry/dead-letter via Service Bus config),
  reusing `app.services.chunking`/`extraction` — no duplicated ingestion code.
- **Bicep:** `infra/azure/main.bicep` (7 feature toggles) + 16 modules, 5 param-file profiles
  (dev min-cost, prod App Service, event-driven, AKS, ML), managed identity + least-privilege
  RBAC + diagnostics per module, no hardcoded secrets/subscription IDs.
- **DevOps:** CI (backend install/typecheck/lint/pytest/security/dependency scan; frontend
  npm ci/tsc/eslint/build; Bicep validation; secret scan; container scan) and CD
  Dev → Staging (approval) → Production (approval), WIF service connections, Key Vault
  variable groups, health checks, rollback instructions. No credentials in YAML.
- **Frontend:** `/azure` page (11 service cards: health, configured/enabled, last check,
  provider mode, safe errors), Local/Azure profile indicator, admin-only non-secret
  settings form (session-only, disabled if the backend endpoint is absent).

## 5. Tests executed (actual, 2026-12-04)

- Backend pytest (full suite, re-run by the coordinator in `/tmp/ragvenv`):
  **109 passed in 25.45 s** (V1: 51; +58 new Azure tests across 7 `test_azure_*.py` files).
  Covered: Azure OpenAI chat/stream/embed + 429 retry + usage/cost + tools passthrough +
  provider contract; AI Search index/hybrid + tenant-filter assertion + pagination + delete;
  DI mocked poll + local fallback; Blob upload/download/delete + no SAS/URL in outputs;
  Key Vault fallback + cache; ML invoke/job status + demo dataset; Azure SQL read-only
  rejection + audit log; Cosmos adapter (mocked); telemetry redaction (secret never in span
  attributes); Content Safety disabled-by-default + flagged case; Speech mocked;
  `/azure-health` (11 services, no secrets) + dashboard endpoint.
- Live smoke (sqlite/mock, no Azure): register 201, login 200, workspace/KB 201, document
  upload 201 (`indexed`), chat 200 with 1 citation, `/azure-health` 200, dashboard 200,
  `/health` OK.
- Frontend (re-run by the coordinator on the final tree): `npx tsc --noEmit` exit 0,
  `npm run lint` clean, `npm run build` success — 19/19 pages, `/azure` 10 kB / 113 kB first load.
- Secret scanner: `scripts/security/scan_secrets.py --path . --exclude scripts/security/test_scan_secrets.py`
  → **0 critical, 3 warnings, exit 0** (see §6). Scanner's own tests: 17 passed.
- Bicep: `az`/`bicep` NOT installed in this VM (exit 127) — **no compiler run**.
  Structural validator `infra/azure/validate_bicep.py`: **165/165 checks passed**
  (17 `.bicep` files, 5 param files; delimiters, params/toggles, module refs, tags,
  diagnostics, managed identity, no hardcoded secrets/subscription GUIDs).
- Pipelines + Compose: all 8 `.azure-pipelines/` YAML files parse; `docker-compose.yml`
  parses (5 services). `docker compose config` NOT run (no Docker); no pipeline has ever
  executed in Azure DevOps.
- Notebooks: all 16 validate with `nbformat.read` after redaction; cell counts unchanged.

## 6. Security fixes

### SAS leak (V2, first priority)
- **Found:** 98 Azure SAS signatures in saved notebook outputs — 03-Quering-AOpenAI.ipynb 69,
  06-First-RAG.ipynb 17, 12-Smart_Agent.ipynb 11, 15-FastAPI-API.ipynb 1 (all the same token on
  `blobstoragefkvar3zbfnzai.blob.core.windows.net`; source cells were already clean).
  This contradicted the V1 report's clean-scan claim — the V1 claim was wrong and is corrected here.
- **Fixed:** all 98 signed URLs replaced with bare URLs + `?<SAS_TOKEN_REDACTED>` placeholders
  (98 placeholders, 0 `sig=` / `sv=` / `se=` remnants). Blob URLs preserved (119/119, 16/16,
  11/11, 1/1), markdown links and cell counts intact. A first redaction pass damaged 6+5
  markdown links (regex consumed `)` delimiters); notebooks were restored from upstream and
  re-redacted with a delimiter-safe regex, then diff-verified.
- **Scanner:** `scripts/security/scan_secrets.py` (stdlib-only, notebook-aware, never prints
  secret values, exit 1 on critical, CI-runnable) — full-tree CI run: **0 critical, 3 warnings**
  (dev-only `SECRET_KEY` default; a docs example URL; a redaction-test fixture). Without the
  documented exclusion, 12 additional criticals appear — all synthetic `FAKE*` fixtures inside
  the scanner's own test file.
- **credentials.env:** still excluded — 0 such files in the tree. 14 notebooks still contain
  `load_dotenv("credentials.env")` in source cells: filename references only, not secrets.
- **Not verified / still owed by the account owner:** whether the leaked SAS token (and the
  upstream `credentials.env` keys) have been rotated or revoked. Redaction does not close the
  incident — if V1 was ever pushed, the token remains in git history. Keys must be rotated by
  the Azure account owner; no rotation is claimed here.
- Full detail: `SECURITY_SCAN_REPORT.md`. `.gitignore` hardened (`credentials.env`, `.env`,
  `*.pfx`, `secrets/`, `id_*`, `infra/azure/main.bicepparam`).

### Other V2 security posture
- Managed identity / Entra ID preferred over long-lived keys everywhere; Key Vault RBAC;
  least-privilege role assignments in Bicep; tenant filters enforced server-side; SQL agent
  read-only; SSRF guards on the API agent; telemetry redaction tested; no secrets in the
  frontend or in `localStorage` beyond the pre-existing V1 JWT pattern (`ars_token`).
- Known placeholder: `.env.example` contains `POSTGRES_PASSWORD=ragstudio-dev-only` — a
  local-dev Compose default, not a real credential; change it for any shared host.

## 7. Deployment readiness

- **Local:** ready. `cp .env.example .env && docker compose up --build` (mock provider needs no keys).
- **Azure:** infrastructure + pipelines are written and structurally validated, but **nothing
  is deployed and no live Azure validation has been performed** (no CLI, no subscription, no
  credentials in this VM). First use must run `az bicep build`, What-If, then a dev-profile
  deploy, and treat the first pipeline run as unproven until green. App Service is the
  recommended first target; AKS is optional. See `docs/AZURE_DEPLOYMENT_GUIDE.md` and
  `docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`.
- **Known gaps:** Azure Functions triggers syntax-checked only (no unit tests; dedupe store is
  a local JSON file — replace with Azure Table/Cosmos for production); no K8s manifests/Helm;
  no deployable dashboards/alerts; `monitor` in `/azure-health` reports `healthy: true` even
  when unconfigured (mode `noop` — healthy-by-absence, not "monitoring active"); Azure
  OpenAI health check probes the endpoint root rather than spending a chat call; Azure Search
  delete is a two-step search-then-delete (no delete-by-filter in the service); two Bicep
  role-definition IDs are parameterized, not hardcoded (Document Intelligence / ML — verify
  the "Cognitive Services User" / "AzureML Data Scientist" GUIDs in the tenant).

## 8. Limitations (honest)

- Docker was **not run** (not installed in this VM); no live LLM/Azure/Tavily testing —
  mock provider is the default; SSE streaming is single-shot (graph completes, then events emit);
  reranker is a local heuristic, not a cross-encoder; evaluation metrics are deterministic
  heuristics, not RAGAS; chat feedback thumbs are local-only in the UI; no screenshots.
- No Azure resource was provisioned, no live Azure call was made, no pipeline ever ran.
  Every "Implemented" status in `AZURE_CAPABILITY_MATRIX.md` means implemented + unit-tested
  with mocks, unless the matrix explicitly says "Documentation only".
- Legacy endpoints are unauthenticated as upstream and return `{answer,…}` not `{final_answer}`.

## 9. Exact startup instructions

### Local (mock provider, no keys)
```bash
unzip Agentic-RAG-Studio-Enterprise-Edition.zip
cp .env.example .env   # set SECRET_KEY; LLM_PROVIDER=mock works with no keys
docker compose up --build   # frontend :3000, backend docs :8000/docs, health :8000/health
```
No-Docker fallback: backend `pip install -r platform/backend/requirements.txt`,
`alembic upgrade head`, `uvicorn app.main:app --port 8000` (from `platform/backend`);
frontend `npm install && npm run dev`. 10-minute smoke test in
`first-run-checklist-windows.md` §4.

### Azure (see docs/AZURE_DEPLOYMENT_GUIDE.md for the full sequence)
```bash
# prerequisites: Azure CLI + a dev subscription + permissions (see docs)
az login
az account set --subscription "<subscription-id>"
cd infra/azure
az bicep build --file main.bicep                       # validate (first run)
az deployment sub what-if --location <region> \
  --template-file main.bicep --parameters @main.bicepparam.example
az deployment sub create --location <region> \
  --template-file main.bicep --parameters @main.bicepparam.example
# then: set Key Vault secrets, configure App Service app settings from .env,
# deploy containers via the Azure DevOps pipeline (.azure-pipelines/)
# and verify GET https://<backend>/health and the /azure page.
```
Profiles: `main.bicepparam.example` (dev), `profile-prod-appservice.bicepparam`,
`profile-event-driven.bicepparam`, `profile-aks.bicepparam`, `profile-ml.bicepparam`.
Do not provision anything automatically — every step above needs explicit authorization
and incurs Azure cost.
