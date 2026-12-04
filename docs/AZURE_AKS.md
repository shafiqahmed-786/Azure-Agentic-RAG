# Azure Kubernetes Service (AKS) — Agentic RAG Studio V2

> Status (2026-12-04): **Documentation only (optional hosting).** No cluster, manifest, or Helm
> chart exists in this build. **LIVE TEST NOT PERFORMED — no Azure subscription in this build
> environment.**

## What is implemented vs not

| Capability | Status |
| --- | --- |
| AKS cluster / node pools | **Not provisioned, not defined** |
| Kubernetes manifests / Helm chart | **Not implemented** |
| Ingress / TLS | **Not implemented** |
| Workload identity | **Not implemented** |

AKS is the **optional** hosting profile. App Service is recommended (see `docs/AZURE_APP_SERVICE.md`
and `docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`). Choose AKS only when you need multi-service
scale-out, custom networking, or GPU node pools — none of which this build requires.

## Source files

- None for AKS. Deployable artefacts that a chart would wrap: `platform/backend/Dockerfile`,
  `platform/frontend/` (Next.js), `docker-compose.yml` (the local topology to mirror: backend,
  frontend, Postgres, Redis, worker).

## Config vars

Same as App Service (`docs/AZURE_APP_SERVICE.md`): `LLM_PROVIDER`, `AZURE_OPENAI_*`,
`AZURE_SEARCH_*`, `DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, `CORS_ORIGINS` — supplied as
Kubernetes Secrets (or better, via the Secrets Store CSI driver backed by Key Vault) and
ConfigMaps, never baked into images.

## Auth mechanism (target)

- Workload Identity (Entra ID) for pods talking to Azure services; no keys in pod specs.
- Platform users: JWT as everywhere else. Ingress: TLS via cert-manager or Application Gateway
  Ingress Controller; Azure AD Application Gateway / front-door auth is not configured.

## Operations (target)

- Deployments: `backend` (FastAPI, 2+ replicas), `frontend` (Next.js), `worker` (RQ, 1+ replicas),
  plus managed Postgres (Azure Database for PostgreSQL — do not run Postgres in-cluster for
  production) and Azure Cache for Redis.
- Probes: liveness/readiness on `GET /health`.
- Scaling: HPA on CPU / request latency for the backend; KEDA on Redis queue depth for the worker
  is the natural fit for ingestion bursts.
- Upgrades: node image upgrades and Kubernetes version upgrades are the operator's recurring cost —
  the main reason App Service is recommended first.

## Tests

- None yet. A `helm template` / `kubeconform` validation step and a kind-based smoke test belong in
  CI before any real cluster exists (see `docs/AZURE_DEVOPS.md`).

## Infra module

- None in V2. AKS Bicep (`Microsoft.ContainerService/managedClusters`) would be a new module. Do
  not provision automatically — a production-shaped cluster is the most expensive profile in
  `docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No cluster was created.

## Limitations

- Entirely unimplemented; no manifests exist to review.
- Highest operational overhead of all profiles; unjustified at this build's scale.
- pgvector requires Azure Database for PostgreSQL Flexible Server with the `vector` extension —
  verify extension support in the chosen region before committing to this profile.

## Exact commands

```bash
# Confirm no K8s manifests exist
find . -name "*.yaml" -path "*k8s*" -o -name "Chart.yaml" | grep -v node_modules || echo "no K8s manifests"

# When implementing (only after App Service is proven)
# az aks create --resource-group <rg> --name <cluster> --node-count 2 --enable-workload-identity
# kubectl apply -f k8s/   # manifests to be written
```
