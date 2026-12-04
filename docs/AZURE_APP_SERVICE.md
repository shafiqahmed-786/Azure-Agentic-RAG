# Azure App Service — Agentic RAG Studio V2

> Status (2026-12-04): **Documentation only (recommended hosting target).** Upstream Bicep for
> App Service is preserved but not re-validated for the V2 `platform/` layout. **LIVE TEST NOT
> PERFORMED — no Azure subscription in this build environment; nothing was deployed.**

## What is implemented vs not

| Capability | Status |
| --- | --- |
| Backend hosted on App Service (Linux, Python) | **Not deployed / not verified** — documented target |
| Frontend hosted on App Service / Static Web Apps | **Not deployed / not verified** — documented target |
| Upstream Bicep for backend + frontend apps | Preserved (`apps/backend/azuredeploy-backend.bicep`, `apps/frontend/azuredeploy-frontend.bicep`), not V2-validated |
| CI/CD deploy to App Service | **Not implemented** (see `docs/AZURE_DEVOPS.md`) |

App Service is the **recommended** production host for the V2 platform: managed, cheapest
production-shaped option, and the closest match to the local Docker Compose topology (one backend
container + one frontend). AKS is optional and only for multi-service scale-out — see
`docs/AZURE_AKS.md` and `docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`.

## Source files

- Backend app: `platform/backend/` (`Dockerfile`, `app/main.py`, `uvicorn app.main:app`).
- Frontend app: `platform/frontend/` (Next.js 14, `npm run build` / `npm start`).
- Upstream Bicep: `apps/backend/azuredeploy-backend.bicep`, `apps/frontend/azuredeploy-frontend.bicep`,
  wired from `infra/main.bicep` (modules `backend` and `frontend`).
- Compose topology being mirrored: `docker-compose.yml` (backend, frontend, Postgres, Redis, worker).

## Config vars

App settings on the backend App Service (names match `.env.example` / `platform/backend/app/config.py`):

| Setting | Notes |
| --- | --- |
| `LLM_PROVIDER` | `azure_openai` in production |
| `AZURE_OPENAI_ENDPOINT` / `AZURE_OPENAI_API_KEY` | Key Vault references in production (see `docs/AZURE_KEY_VAULT.md`) |
| `AZURE_OPENAI_CHAT_DEPLOYMENT` / `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` | Deployment names |
| `AZURE_SEARCH_ENDPOINT` / `AZURE_SEARCH_KEY` / `AZURE_SEARCH_INDEX` | |
| `DATABASE_URL` | Azure Database for PostgreSQL (or the Postgres container); pgvector required |
| `REDIS_URL` | Azure Cache for Redis |
| `SECRET_KEY` | Per-environment, generated — never the dev default |
| `CORS_ORIGINS` | Frontend origin only in production (not `*`) |

## Auth mechanism

- Platform users: JWT (unchanged from local). App Service Authentication (Easy Auth / Entra ID) is
  **not** configured — do not assume it; adding it is a separate, deliberate step.
- Service-to-service: API keys from env / Key Vault references; managed identity is the target
  (see `docs/AZURE_SECURITY_AND_RBAC.md`).

## Operations

- Build: backend `docker build` from `platform/backend/Dockerfile` (or `azd` packaging); frontend
  `npm run build` then serve with `npm start` (or Static Web Apps).
- Deploy: `az webapp up` / `az webapp deploy` for a first manual deploy; pipeline-based deploys per
  `docs/AZURE_DEVOPS.md` once a pipeline exists.
- Scale: backend App Service Plan B1+ for dev, P1v3+ for production; always-on for the worker path
  (RQ worker needs a continuously running process — use a separate WebJob/container or the worker
  service, not the request-serving app alone).
- Health: `GET /health` is the readiness probe; `GET /api/v1/providers/azure-health` is the V2
  Azure status endpoint for the frontend page.

## Tests

- No deployment tests exist. Pre-deploy gates: backend `python -m pytest -q`, frontend
  `npx tsc --noEmit && npm run lint && npm run build` (all green 2026-12-04 locally).
- A smoke test against the deployed URL (register → workspace → KB → upload → chat with citation)
  is required after any first deploy — it has never been run against Azure.

## Infra module

`infra/main.bicep` (modules `backend`, `frontend`) + `apps/backend/azuredeploy-backend.bicep` +
`apps/frontend/azuredeploy-frontend.bicep` — upstream, targeting the old `apps/` layout. A V2
module for `platform/` is owned by the infra agent; do not run `azd up` against the current files
without that review.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No App Service was created and
no deploy was attempted.

## Limitations

- Upstream Bicep is stale relative to `platform/`; applying it may provision the legacy layout.
- The RQ worker has no App Service-native home yet — it needs a WebJob, a second app, or a
  container instance; running it inside the request app is not a supported shape.
- WebSockets/SSE: the chat stream uses SSE; verify the plan supports long-lived responses and
  configure `WEBSITES_PORT` / startup command correctly for the container.

## Exact commands

```bash
# Local verification before any deploy
cd platform/backend && python -m pytest -q
cd platform/frontend && npx tsc --noEmit && npm run lint && npm run build

# First manual deploy (ONLY after infra review; do not run speculatively)
# az login
# az webapp up --name <backend-app> --resource-group <rg> --runtime "PYTHON:3.12"
# az webapp config appsettings set --name <backend-app> --resource-group <rg> \
#   --settings LLM_PROVIDER=azure_openai AZURE_OPENAI_ENDPOINT=...
```
