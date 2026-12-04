# Cloud Cost and Deployment Profiles — Agentic RAG Studio V2

> Status (2026-12-04): estimates and guidance only. **No Azure resources were provisioned and no
> cost was incurred or measured from this build.** Prices are indicative, vary by region and
> change over time — always confirm in the [Azure pricing calculator](https://azure.microsoft.com/en-us/pricing/calculator/)
> before provisioning. **Do not provision automatically** — every profile below requires a human
> decision and approval.

## Cost-aware choices (apply to every profile)

- **Mock provider by default.** The stack runs end-to-end with `LLM_PROVIDER=mock` and no paid
  LLM key. Pay for Azure OpenAI only when you need real model quality.
- **Cheapest model that answers the question.** Prefer smaller/cheaper chat deployments for
  evaluation and dev; reserve the flagship model for production chat.
- **Short context, small top-k.** Retrieval cost is driven by embedding calls and prompt tokens:
  keep `CHUNK_SIZE` / top-k modest (defaults: chunk 1000, overlap 200, top-k 5) and do not raise
  them without measuring answer quality.
- **Text-layer PDFs stay local.** Document Intelligence is pay-per-page — route only scanned
  PDFs to it (see `docs/AZURE_DOCUMENT_INTELLIGENCE.md`).
- **Turn off what you are not using.** Dev resources (App Service, Postgres, Search, OpenAI
  deployments) bill while they exist, not while they are used. Delete dev resource groups when a
  test cycle ends; use `az group delete` deliberately, never on production.
- **Monitor from day one.** Enable cost alerts (budget + 50%/80%/100% thresholds) on every
  subscription that holds these resources, even for dev.

## Profiles

### 1. Dev — min-cost

Goal: the cheapest Azure footprint that still exercises the real Azure services.

| Resource | Shape | Notes |
| --- | --- | --- |
| App Service | B1 (Basic) | Backend + frontend, always-on off for dev if acceptable |
| Azure Database for PostgreSQL | Burstable B1ms | pgvector extension required — verify availability |
| Azure Cache for Redis | Basic C0 | No persistence; fine for dev queues |
| Azure AI Search | Basic | Smallest tier; index size limits apply |
| Azure OpenAI | Pay-as-you-go, 1 chat + 1 embedding deployment | Quota-gated; request the smallest TPM that works |
| Key Vault | Standard | Cheap; use RBAC model |
| Azure Monitor | Pay-as-you-go, 30-day retention | Sample traces |

Indicative order of magnitude: low hundreds of USD/month at most, dominated by App Service +
Postgres. **Do not provision automatically** — create the resource group, then each resource, with
a human confirming each step.

### 2. Prod — App Service (recommended)

| Resource | Shape | Notes |
| --- | --- | --- |
| App Service Plan | P1v3 (or P2v3) | Always-on; separate plan for the worker if needed |
| Azure Database for PostgreSQL | General Purpose, zone-redundant | Automated backups on; pgvector verified |
| Azure Cache for Redis | Standard C1+ | Persistence + replication |
| Azure AI Search | Standard S1 | SLA-backed; scale replicas for query load |
| Azure OpenAI | Pay-as-you-go, production TPM quota | Set per-deployment rate limits; alert on spend |
| Key Vault | Standard, purge protection on | RBAC model |
| Blob Storage | Hot tier, ZRS | Uploads; lifecycle to Cool after 30 days |
| Azure Monitor | Pay-as-you-go, 90-day retention | Dashboards + alerts (see `docs/AZURE_MONITORING.md`) |

Indicative order of magnitude: mid hundreds to low thousands of USD/month, dominated by App
Service plan + Postgres + Search. The biggest lever is Azure OpenAI token volume — measure it via
the analytics dashboard before scaling the plan.

### 3. Event-driven

Same data services as Prod, but ingestion moves to Azure Functions (Consumption or Flex
Consumption) triggered by Blob uploads, and the RQ worker is removed or kept only for local runs.

- Functions bill per execution + GB-s — cheap at low volume, spiky at high volume; set a daily
  spending guard.
- Blob Storage becomes the upload front door; the backend no longer stores files on local disk.
- Keep the App Service backend for API/chat; Functions only handle ingestion events.

Use when ingestion is bursty (bulk uploads) and idle most of the time. Do not choose it for
steady ingestion — the worker is simpler and cheaper then.

### 4. AKS

| Resource | Shape | Notes |
| --- | --- | --- |
| AKS | 2+ node pools (system + user), Standard_D2s_v5 or similar | Most expensive profile; cluster + nodes bill 24/7 |
| Managed data services | As Prod | Do not run Postgres/Redis in-cluster for production |
| Ingress / TLS | Application Gateway or NGINX ingress + cert-manager | Extra cost and ops |

Use only for multi-service scale-out, custom networking, or GPU node pools. At this build's scale
it is unjustified — App Service delivers the same product for less money and far less operations.
**Do not provision automatically.**

### 5. ML (evaluation / custom models)

Azure ML workspace + compute instances/clusters for batch evaluation and managed endpoints. This
is the most variable cost in the whole document: a single GPU compute instance left running
dwarfs the rest of the stack. Rules:

- Use serverless / auto-shutdown compute; never leave a GPU instance running unattended.
- Run evaluations as batch jobs, not always-on endpoints, unless the endpoint serves live traffic.
- Keep the local evaluation path (`platform/backend/app/services/evaluation.py`) as the default;
  Azure ML is scale-out, not a requirement.

## What not to do

- Do not provision a production-shaped environment to "try it out" — use the Local profile or the
  Dev profile and delete it afterwards.
- Do not set high Azure OpenAI TPM quotas "just in case" — quota is a cost control.
- Do not enable geo-redundant storage, zone redundancy, or multi-region Search until the product
  needs them; each roughly doubles the relevant line item.
- Do not run `azd up` against the upstream Bicep without the infra agent's V2 review — it may
  provision the legacy layout at production shape.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No cost figure above was
measured; all of them are planning estimates.

## Exact commands

```bash
# Price a profile before provisioning (browser)
# https://azure.microsoft.com/en-us/pricing/calculator/

# After provisioning: set a budget alert (target — do not run without approval)
# az consumption budget create --amount 100 --budget-name rag-studio-dev \
#   --resource-group <rg> --time-grain Monthly --category Cost \
#   --notifications ...

# Delete a dev environment when done (irreversible — confirm the resource group name twice)
# az group delete --name <dev-rg> --yes
```
