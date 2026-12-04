# Azure Deployment Guide — Agentic RAG Studio V2

> Status (2026-12-04): **Documentation only — no deployment has been performed from this build.**
> **LIVE TEST NOT PERFORMED — no Azure subscription in this build environment.** Every command in
> the Azure sections below is a target procedure, not a verified run. **Do not provision
> automatically** — every step that creates billable resources is marked, and a human must approve
> each one.

## Profiles at a glance

| Profile | Host | When to use | Doc |
| --- | --- | --- | --- |
| Local | Docker Compose / bare metal | Development, first run, evaluation | `docs/LOCAL_DEVELOPMENT.md` |
| Dev (min-cost Azure) | App Service B1 + Basic Postgres/Redis | Shared dev/test on Azure | `docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md` |
| Prod (App Service) — **recommended** | App Service P1v3+ + managed Postgres/Redis | Production | `docs/AZURE_APP_SERVICE.md` |
| Event-driven | Functions + Blob + App Service backend | Spiky ingestion workloads | `docs/AZURE_FUNCTIONS.md` |
| AKS — optional | AKS + managed data services | Multi-service scale-out only | `docs/AZURE_AKS.md` |

The frontend Azure Integrations page (`/azure`) shows the active profile from the backend health
endpoint's `profile` field and falls back to `Local`.

## Prerequisites

- Azure CLI: `az --version` (install: `winget install Microsoft.AzureCLI` on Windows,
  `brew install azure-cli` on macOS). Then `az login`.
- An Azure subscription with permission to create resource groups. Confirm quota for Azure OpenAI
  (model deployments are quota-gated per region — request quota before deploy day).
- Local verification first: backend `python -m pytest -q`, frontend
  `npx tsc --noEmit && npm run lint && npm run build` — all green locally on 2026-12-04.
- Secrets ready in Key Vault or as CLI-provided values — never in files committed to git.

## Local quickstart (verified path)

```powershell
# Windows PowerShell, project root
Copy-Item .env.example .env
# Edit .env: set a real SECRET_KEY; leave LLM_PROVIDER=mock for the first run
docker compose config
docker compose up --build
# Frontend http://localhost:3000 · Backend docs http://localhost:8000/docs · Health http://localhost:8000/health
```

Without Docker: backend `pip install -r requirements.txt`, `alembic upgrade head`,
`uvicorn app.main:app --port 8000`; frontend `npm install && npm run dev`. Full steps in
`docs/LOCAL_DEVELOPMENT.md` and the first-run checklist.

## Azure deploy — App Service (recommended, target procedure)

These steps are **not verified** — the upstream Bicep they would replace has not been
re-validated for the V2 `platform/` layout, and the V2 Bicep work is owned by the infra agent.
Treat this as the procedure to validate, not a runbook that has been run.

```bash
# 1. Log in and pick the subscription (creates no resources)
az login
az account set --subscription "<subscription-id>"

# 2. Create the resource group (BILLABLE from here on — human approval required)
az group create --name <rg> --location <location>

# 3. Provision data services (BILLABLE)
#    Azure Database for PostgreSQL Flexible Server with pgvector, Azure Cache for Redis,
#    Azure AI Search, Azure OpenAI (chat + embedding deployments), Key Vault.
#    Prefer the V2 Bicep modules once the infra agent lands them; until then provision
#    via the portal or CLI one resource at a time and record each name.

# 4. Deploy the backend (after infra review)
#    Build the image from platform/backend/Dockerfile, push to ACR, deploy to the App Service.
#    Set app settings from docs/AZURE_APP_SERVICE.md (Key Vault references for secrets).

# 5. Deploy the frontend (Next.js: App Service or Static Web Apps)
#    Set NEXT_PUBLIC_API_URL to the backend URL.

# 6. Verify
curl -s https://<backend-app>.azurewebsites.net/health
# Then in the browser: register → workspace → knowledge base → upload → chat with citation,
# and check the /azure page shows the services as Configured/Healthy.
```

## Azure deploy — AKS (optional, target procedure)

Only after App Service is proven. Build the same images, push to ACR, apply manifests (to be
written — none exist yet), and verify the same smoke test. See `docs/AZURE_AKS.md`.

## Orchestration diagram

```mermaid
flowchart TB
    DEV[Developer] -->|git push| CI[CI: pytest + tsc + lint + build + secret scan]
    CI -->|green| ACR[(Azure Container Registry)]
    ACR --> APP[App Service: backend + frontend]
    APP --> PG[(Azure Database for PostgreSQL + pgvector)]
    APP --> RD[(Azure Cache for Redis)]
    APP --> AOAI[Azure OpenAI]
    APP --> AZS[Azure AI Search]
    APP --> KV[(Key Vault — secrets)]
    APP --> MON[Azure Monitor]
    CI -.->|optional| AKS[AKS cluster]
```

## Verification / troubleshooting

| Symptom | Check |
| --- | --- |
| `/health` fails | App Service logs (`az webapp log tail`); `SECRET_KEY` set; `DATABASE_URL` reachable |
| Azure page shows Unconfigured | App settings contain the `AZURE_*` vars; restart after changing settings |
| Azure page shows Unknown | `GET /api/v1/providers/azure-health` missing — backend V2 endpoint not deployed |
| Chat fails with provider error | `GET /api/v1/providers` detail field; deployment names match the Azure OpenAI resource |
| Ingestion stuck at queued | RQ worker running (separate WebJob/container); Redis reachable |
| 403 from Azure AI Search | Key correct; index name matches `AZURE_SEARCH_INDEX`; index has the `embedding` field |

## Rollback

Re-deploy the previous image tag to the App Service slot; the backend is stateless, so rollback is
an image swap. Do not auto-rollback a database migration — check `alembic` history first.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No resource group, App Service,
or database was created from this build, and no deploy command above has been run.
