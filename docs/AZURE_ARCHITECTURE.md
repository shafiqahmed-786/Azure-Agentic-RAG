# Azure Architecture — Agentic RAG Studio V2 (Enterprise Azure Edition)

> Status (2026-12-04): this document describes the V2 Azure target architecture and what is
> actually wired in this build. **LIVE TEST NOT PERFORMED — no Azure subscription in this build
> environment, no Docker, no Azure credentials.** Anything marked "implemented" below was verified
> against real code in this repo; anything else is labelled **Documentation only** or **Not
> implemented**. Do not provision Azure resources from this document without a human review —
> provisioning costs money and creates live resources.

## What is implemented vs not

| Area | Status in this build |
| --- | --- |
| Azure OpenAI chat + embeddings (REST, retry, configurable api-version `2024-10-21`) | Implemented, live test not performed |
| Azure AI Search (search + indexing + deletion + hybrid/semantic, REST `2024-07-01`) | Implemented, live test not performed |
| Azure Document Intelligence parser (`azure_di`, `prebuilt-layout`, api-version `2024-11-30`) | Implemented, live test not performed |
| Azure ML endpoint scoring + job REST + embedding provider | Implemented, live test not performed |
| Blob Storage provider (Entra ID default) | Implemented, live test not performed |
| Key Vault secret resolution (env-wins, TTL cache) | Implemented, live test not performed |
| Azure SQL read-only data source | Implemented, live test not performed |
| Cosmos DB checkpointer + metadata adapter (lazy) | Implemented, live test not performed |
| Azure Monitor / OpenTelemetry exporter | Implemented, live test not performed |
| Azure Functions ingestion triggers | Documentation only |
| App Service / AKS hosting | Documentation only (upstream Bicep preserved, not V2-verified) |
| Azure DevOps pipelines | Documentation only (`.azure-pipelines/` exists but is empty) |

## Overall Azure architecture

```mermaid
flowchart TB
    User([User / browser]) --> FE[Next.js frontend<br/>platform/frontend]
    FE -->|REST + SSE, JWT Bearer| API[FastAPI backend<br/>platform/backend :8000]
    API --> PG[(PostgreSQL 16 + pgvector<br/>app data + vectors — local default)]
    API --> RD[(Redis 7 — RQ queue)]
    RD --> WK[RQ worker — ingestion jobs]
    API --> AOAI[Azure OpenAI<br/>chat + embeddings]
    API --> AZS[Azure AI Search<br/>vector + hybrid search]
    API --> CDB[(Cosmos DB<br/>LangGraph checkpointer)]
    API -.->|doc-only| DI[Azure Document Intelligence]
    API -.->|doc-only| BLOB[Azure Blob Storage]
    API -.->|doc-only| KV[Azure Key Vault]
    API -.->|doc-only| AML[Azure ML endpoints]
    API -.->|doc-only| ASQL[(Azure SQL)]
    API --> MON[Azure Monitor<br/>logs / metrics / traces — doc-only]
    BLOB -.->|event, doc-only| FUNC[Azure Functions<br/>blob-triggered ingestion]
    FUNC --> API
    KV -.->|secrets| API
    KV -.->|secrets| AOAI
```

## Deployment profiles

The backend exposes a deployment profile (see `docs/AZURE_DEPLOYMENT_GUIDE.md` and the
frontend Azure Integrations page, `platform/frontend/src/app/(app)/azure/page.tsx`, which reads
`GET /api/v1/providers/azure-health` and its `profile` field):

| Profile | Meaning |
| --- | --- |
| `local` (default) | Postgres/pgvector + Redis locally (or Docker Compose), mock LLM provider by default. No Azure needed. |
| `azure` | Backend hosted on App Service (recommended) or AKS (optional); Azure OpenAI + Azure AI Search configured; secrets in Key Vault; observability in Azure Monitor. |

The frontend falls back to `Local` when the health endpoint is absent or returns no profile.

## Source files

| Component | Path |
| --- | --- |
| Backend providers (Azure OpenAI REST) | `platform/backend/app/services/providers.py` |
| Vector stores (Azure AI Search REST) | `platform/backend/app/services/vectorstore.py` |
| Cosmos DB checkpointer adapter | `platform/backend/app/agents/cosmos_checkpointer.py` |
| Environment config (all `AZURE_*` fields) | `platform/backend/app/config.py` |
| Provider status router | `platform/backend/app/routers/providers.py` |
| Frontend Azure page | `platform/frontend/src/app/(app)/azure/page.tsx` |
| Upstream Bicep (preserved, not V2-verified) | `infra/main.bicep`, `infra/core/ai/cognitiveservices.bicep`, `azuredeploy.bicep`, `apps/backend/azuredeploy-backend.bicep`, `apps/frontend/azuredeploy-frontend.bicep` |
| azd manifest | `azure.yaml` |

## Config vars

All Azure settings are environment variables (see `.env.example` and `platform/backend/app/config.py`).
No secrets are committed, logged, or returned by any API.

- `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`
- `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_KEY`, `AZURE_SEARCH_INDEX`
- `AZURE_COSMOSDB_ENDPOINT`, `AZURE_COSMOSDB_KEY`, `AZURE_COSMOSDB_NAME`, `AZURE_COSMOSDB_CONTAINER_NAME`
- `LLM_PROVIDER` (`mock` | `azure_openai` | `openai` | `ollama`) — selects the active provider

Planned / documentation-only vars (no code reads them yet): `AZURE_FUNCTIONS_INGEST_URL`,
`AZURE_FUNCTIONS_KEY`, `AZURE_ML_WORKSPACE` (management-plane only — see `AZURE_MACHINE_LEARNING.md`),
`AZURE_SQL_CONNECTION_STRING` is implemented (see `AZURE_DATA_SERVICES.md`).

## Auth mechanism

- **Azure OpenAI / AI Search (implemented):** API-key auth over HTTPS. Keys come from environment
  variables only; the backend never returns them (`GET /api/v1/providers` returns only
  `configured: true/false`). Key Vault resolution is implemented (`keyvault.py`: env wins, Key
  Vault fallback via lazy `DefaultAzureCredential`); managed identity is the documented
  production target (see `docs/AZURE_KEY_VAULT.md` and `docs/AZURE_SECURITY_AND_RBAC.md`).
- **Cosmos DB (implemented adapter):** account key from env vars, passed to the upstream
  `AsyncCosmosDBSaver` only when all four `AZURE_COSMOSDB_*` vars are set.
- **Users of the platform:** JWT Bearer tokens (access + refresh) issued by the backend; the frontend
  stores them in `localStorage` (`ars_token` / `ars_refresh`) — a known XSS trade-off documented in
  `docs/ARCHITECTURE.md`. Azure AD / Entra ID sign-in is not implemented.

## Operations

- Local first run: see `docs/LOCAL_DEVELOPMENT.md` and the first-run checklist.
- Azure deploy: see `docs/AZURE_DEPLOYMENT_GUIDE.md` (App Service recommended, AKS optional).
- Health: `GET /health` (backend liveness) and `GET /api/v1/providers/azure-health` (V2 per-service
  Azure health; may not exist yet — the frontend degrades to "Unknown" if it 404s).
- Provider status: `GET /api/v1/providers` (no secrets in the response).

## Tests

- Backend pytest suite: `platform/backend/tests/` (51 passed at V1 packaging; V2 suite owned by the
  coordinator — see `IMPLEMENTATION_PROGRESS.md`). Azure provider tests are mocked (httpx transport
  mocks); no live Azure calls are made in tests.
- Frontend: `npx tsc --noEmit`, `npm run lint`, `npm run build` in `platform/frontend` — green on
  2026-12-04 including the new `/azure` route.

## Infra module

Upstream Bicep is preserved under `infra/` and `azuredeploy.bicep` (azd-style: `infra/main.bicep`
provisions the OpenAI account via `infra/core/ai/cognitiveservices.bicep`, plus `azuredeploy.bicep`,
`apps/backend/azuredeploy-backend.bicep`, `apps/frontend/azuredeploy-frontend.bicep`). It has **not**
been re-validated for the V2 `platform/` layout and must not be applied blindly. V2 Bicep work is
owned by the infra agent — see `IMPLEMENTATION_PROGRESS.md`.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No Azure resource was created,
no Azure endpoint was called, and no Azure connectivity is claimed. All Azure statuses in the UI
come from the backend health endpoint, which reports configuration and (when implemented) probe
results; "Unconfigured" is shown when the corresponding env vars are absent.

## Limitations

- Azure AI Search has no index creation / schema management — the index must exist with the
  expected fields.
- No streaming / usage / cost accounting in the Azure OpenAI REST provider (retry + backoff are
  implemented).
- Managed identity is implemented in the lazy credential paths (Key Vault, Blob, ML management
  plane); Entra ID sign-in for platform users is not implemented.
- The upstream Bicep targets the old `apps/` layout, not `platform/`; `azd up` against it is
  unverified and may fail or provision the wrong shape.
- The SAS token incident: 98 leaked SAS tokens were redacted from `notebooks/*.ipynb` in V2
  (98 → 0 `sig=` occurrences, verified 2026-12-04). See `docs/SECURITY.md`.

## Exact commands

```bash
# Local backend (mock provider, no Azure needed)
cd platform/backend
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --port 8000

# Local frontend
cd platform/frontend
npm install
npm run dev        # http://localhost:3000

# Verify the SAS redaction (V2 security fix)
grep -o "sig=" notebooks/*.ipynb | wc -l   # expect 0

# Backend tests (mocked Azure only — no live calls)
cd platform/backend
python -m pytest -q
```
