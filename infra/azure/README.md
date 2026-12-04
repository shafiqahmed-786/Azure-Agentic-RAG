# Azure Infrastructure — Agentic RAG Studio (Enterprise Azure Edition)

Bicep infrastructure for deploying Agentic RAG Studio to Azure. One entry
point (`main.bicep`), 16 modules, 5 deployment profiles. No secret or
subscription ID is hardcoded anywhere in this tree; database admin passwords
are `@secure()` parameters with no default and are supplied at deploy time
from Key Vault.

## Legacy vs new — read this first

- **`infra/` (legacy, untouched).** The upstream `azd` sample's Bicep
  (`infra/main.bicep`, `infra/core/`, `infra/scripts/`). It provisions the
  original sample (App Service + Cognitive Search + OpenAI + SQL) and is
  kept for reference and for `azd up` flows. Do not edit it as part of the
  Enterprise Edition work.
- **`infra/azure/` (new, this directory).** The Enterprise Edition
  infrastructure: the platform backend/frontend, pgvector Postgres,
  Key Vault + managed identity, Log Analytics diagnostics on every
  resource, and optional AKS / Functions / Service Bus / Cosmos DB /
  ML / Azure SQL pieces behind feature toggles. This is what the Azure
  DevOps pipelines (`.azure-pipelines/`) validate and deploy.

## Modules (`modules/`)

| Module | Resource(s) | Identity / RBAC |
|---|---|---|
| `log-analytics.bicep` | Log Analytics workspace (diagnostics sink) | — (is the sink) |
| `app-insights.bicep` | Application Insights (workspace-based) | — |
| `key-vault.bicep` | Key Vault (RBAC auth, soft delete, purge protection, network Deny) | Key Vault Secrets User for the app identity |
| `storage.bicep` | StorageV2, TLS 1.2, no public blob access, shared-key auth off; containers `uploads`, `documents`, `backups` | Blob Data Contributor / Reader |
| `container-registry.bicep` | ACR, admin user off | AcrPull |
| `app-service.bicep` | App Service Plan + Linux Web App (Python 3.12, HTTPS only, `/health` check) | System-assigned MI (+ optional user-assigned); Key Vault Secrets User |
| `functions.bicep` | Consumption-plan Function App (Python 3.12) | System-assigned MI; identity-based storage connection (no storage key) |
| `aks.bicep` | AKS cluster, AAD-managed RBAC, Azure CNI | System-assigned MI; AcrPull for the kubelet identity |
| `ai-search.bicep` | Azure AI Search | System-assigned MI; Search Index Data Contributor / Reader |
| `azure-openai.bicep` | Azure OpenAI + chat + embedding deployments | System-assigned MI; Cognitive Services OpenAI User |
| `document-intelligence.bicep` | Document Intelligence (Form Recognizer) | System-assigned MI; caller role passed in explicitly (verify the GUID) |
| `machine-learning.bicep` | ML workspace (public network access off) | System-assigned MI; caller role passed in explicitly |
| `service-bus.bicep` | Service Bus namespace + `default`, `ingestion` queues | System-assigned MI; Service Bus Data Sender |
| `postgres.bicep` | PostgreSQL Flexible Server 16 (pgvector) + `ragstudio` DB | Admin password via `@secure()` param only |
| `azure-sql.bicep` | Azure SQL server + DB (legacy parity) | Admin password via `@secure()` param only |
| `cosmos-db.bicep` | Cosmos DB (NoSQL), `disableLocalAuth: true`, `chat_history` + `agent_runs` | System-assigned MI; Built-in Data Contributor scoped to the database |

Every module takes `location`, `tags`, and `logAnalyticsWorkspaceId`, and
emits diagnostics (`allLogs` + `AllMetrics`) to Log Analytics — except
`log-analytics` itself, which is the sink. Secure defaults throughout: TLS
1.2 minimum, HTTPS only, no public blob access, no hardcoded secrets.

## Deployment profiles

One `main.bicep`, five profiles. Profiles are parameter files, not
duplicate mains. The dev profile is the example file; the other four are
checked in alongside it.

| Profile | File | What it deploys |
|---|---|---|
| dev (min cost) | `main.bicepparam.example` | App Service (B1) + foundation; everything optional off |
| prod-appservice | `profile-prod-appservice.bicepparam` | App Service (P1v3) + Functions + Service Bus + Cosmos DB |
| event-driven | `profile-event-driven.bicepparam` | App Service + Functions + Service Bus (no Cosmos/AKS) |
| aks | `profile-aks.bicepparam` | AKS + Functions + ACR (no App Service) |
| ml | `profile-ml.bicepparam` | App Service (B1) + ML workspace (network access off) |

Foundation (always deployed): Log Analytics, App Insights, Key Vault,
Storage, Container Registry, AI Search, Azure OpenAI, Document
Intelligence, PostgreSQL.

Feature toggles in `main.bicep`: `deployAppService`, `deployFunctions`,
`deployAks`, `deployMl`, `deployEventDriven`, `deployCosmos`,
`deployAzureSql`.

## Prerequisites

- Azure CLI (`az`) with the Bicep CLI (`az bicep install`), and an Azure
  subscription you can deploy to. Neither is installed in the build VM
  used to author this — see "Validation status" below.
- A resource group is created by the deployment itself
  (`rg-<environmentName>` unless `resourceGroupName` is set).
- Key Vault secrets the app needs at runtime (`database-url`,
  `secret-key`, provider keys) must be written to the vault after the
  infra deploy; the App Service app settings reference them as
  `@Microsoft.KeyVault(VaultName=...;SecretName=...)`.

## Deploy / validate / what-if / cleanup

```bash
# 0. Log in (workload identity federation in CI; interactive here)
az login
az account set --subscription "<subscription-id-or-name>"

# 1. Compile (no deployment) — the real compiler check
az bicep build --file infra/azure/main.bicep
for f in infra/azure/modules/*.bicep; do az bicep build --file "$f" --stdout > /dev/null; done

# 2. Offline structural validation (no Azure CLI needed)
python infra/azure/validate_bicep.py

# 3. What-If (dev profile; shows what would change, deploys nothing)
az deployment sub what-if --location eastus \
  --template-file infra/azure/main.bicep \
  --parameters infra/azure/main.bicepparam.example \
  --parameters postgresAdminPassword="$(az keyvault secret show \
      --vault-name <vault> --name postgres-admin-password --query value -o tsv)"

# 4. Deploy (dev profile)
cp infra/azure/main.bicepparam.example infra/azure/main.bicepparam
az deployment sub create --location eastus \
  --template-file infra/azure/main.bicep \
  --parameters infra/azure/main.bicepparam \
  --parameters postgresAdminPassword="$(az keyvault secret show \
      --vault-name <vault> --name postgres-admin-password --query value -o tsv)"
# NOTE: infra/azure/main.bicepparam is git-ignored — never commit a filled-in
# copy. The profile files (*.bicepparam) contain no secret values.

# 5. Two-pass RBAC: the first deploy prints appServicePrincipalId.
#    Re-run the deploy with it (and functionPrincipalId when Functions is
#    on) to fill in the Storage / AI Search / OpenAI / Cosmos / Service Bus
#    data-plane roles:
az deployment sub create --location eastus \
  --template-file infra/azure/main.bicep \
  --parameters infra/azure/main.bicepparam \
  --parameters postgresAdminPassword="<from Key Vault>" \
  --parameters appServicePrincipalId="<object-id from step 4 output>" \
  --parameters functionPrincipalId="<object-id from step 4 output>"

# 6. Cleanup — deletes the whole resource group and everything in it
az group delete --name rg-dev --yes --no-wait
# (or: az deployment sub create ... then delete the resource group in the
#  Azure Portal; there is no `azd down` equivalent for this template)
```

## Pipelines

`.azure-pipelines/azure-pipelines.yml` runs CI (backend, frontend,
security scan, infra validation, container build) on PR/push, then CD
Dev → Staging (approval) → Production (approval). Infra validation runs
`az bicep build` on every Bicep file plus the offline validator plus a
gated What-If. Service connections use workload identity federation; secrets
come from Key Vault variable groups. See the pipeline files for the exact
commands and the rollback procedures.

## Validation status (honest)

Authored and structurally validated in a VM **without** Azure CLI, Bicep,
Docker, or Azure credentials — so no live deployment or service connection
was verified here. What was actually run (2026-12-04):

| Check | Command | Result |
|---|---|---|
| Azure CLI present? | `az --version` | **not installed** (`command not found`, exit 127) |
| Bicep CLI present? | `bicep --version` | **not installed** (`command not found`, exit 127) |
| `az bicep build` | — | **not run** (no CLI; do not claim a compile pass) |
| Structural validation | `python infra/azure/validate_bicep.py` | **165 checks passed, 0 failed** (17 `.bicep` files, 5 param files) |
| Pipeline YAML parse | `yaml.safe_load` on all 8 files | **all parse**; all 7 template references resolve |
| Secret scan (full tree) | `python scripts/security/scan_secrets.py --path . --exclude 'scripts/security/test_scan_secrets.py'` | **0 critical, 3 warnings** (all non-critical, explained in `SECURITY_SCAN_REPORT.md`) |
| docker-compose | `yaml.safe_load` + service/template checks | **parses** (5 services, 3 volumes); `docker compose config` **not run** (no Docker) |

Before first production use: install the Azure CLI, run
`az bicep build` on every file, run What-If for the chosen profile, and
deploy to a dev subscription first.
