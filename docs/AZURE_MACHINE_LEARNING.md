# Azure Machine Learning — Agentic RAG Studio V2

> Status (2026-12-04): **Implemented, live test not performed.** REST adapters (no SDK) for
> endpoint scoring, job submission/status, and an embedding provider. **LIVE TEST NOT PERFORMED
> — no Azure subscription in this build environment.**

## What is implemented vs not

| Capability | Status |
| --- | --- |
| Managed online endpoints (scoring) | Implemented (`invoke_endpoint`, REST with timeout + retry on 429/5xx) |
| Embedding provider over an ML endpoint | Implemented (`MLEndpointEmbeddingProvider`, via `LLM_PROVIDER=azure_ml` for embeddings only) |
| Job submission / status (management-plane REST) | Implemented (`submit_job` / `get_job_status`; Entra token via lazy `DefaultAzureCredential`) |
| Model metadata (MLflow-style dataclass) | Implemented (`MLModelMetadata`) |
| Azure ML prompt flow / evaluation jobs | **Not implemented** |
| RAG evaluation on Azure ML | **Not implemented** (evaluation is local: `platform/backend/app/services/evaluation.py`) |

The platform's evaluation feature runs locally against whichever LLM provider is configured.
Azure ML adds managed scale-out for evaluation and hosting of custom models; it is not
required for the core product.

## Source files

- `platform/backend/app/services/azure_ml.py` — `MLModelMetadata`, `submit_job` /
  `get_job_status`, `invoke_endpoint`, `MLEndpointEmbeddingProvider`, `ml_health_check()`.
  REST / `httpx` only — deliberately no `azureml-core` SDK (heavy, version-fragile).
- `platform/backend/app/config.py` — `AZURE_ML_WORKSPACE`, `AZURE_ML_ENDPOINT_URL`,
  `AZURE_ML_ENDPOINT_KEY`, `AZURE_ML_EMBEDDING_DIM` (default 1536), plus
  `AZURE_SUBSCRIPTION_ID` / `AZURE_RESOURCE_GROUP` for management-plane calls.
- Health wiring: `platform/backend/app/routers/providers.py` (`/azure-health`, key `ml`).
- Related local code: `platform/backend/app/services/evaluation.py`,
  `platform/backend/app/routers/evaluations.py`, `platform/frontend/src/app/(app)/evaluation/`.

## Config vars

| Variable | Purpose |
| --- | --- |
| `AZURE_ML_WORKSPACE` | Workspace name (management-plane calls) |
| `AZURE_ML_RESOURCE_GROUP` | Resource group of the workspace |
| `AZURE_SUBSCRIPTION_ID` | Subscription id |
| `AZURE_ML_ENDPOINT_URL` | Managed online endpoint scoring URI |
| `AZURE_ML_ENDPOINT_KEY` | Endpoint key. Secret — env only. |
| `AZURE_ML_EMBEDDING_DIM` | Embedding dimension, default 1536 |

## Auth mechanism

Entra ID via lazy `DefaultAzureCredential` (`azure-identity`) for management-plane operations;
key auth (`Authorization: Bearer <key>`) for online-endpoint scoring. Managed identity is the
recommended production path — see `docs/AZURE_SECURITY_AND_RBAC.md`. Never store endpoint keys
in code or docs.

## Operations

- Deploy a fine-tuned or open model to a managed online endpoint; the embedding provider
  (`MLEndpointEmbeddingProvider`, implementing the existing `EmbeddingProvider` interface in
  `platform/backend/app/services/providers.py`) calls its scoring URI. Chat still needs a chat
  provider — ML endpoints serve embeddings only in this build.
- Run batch evaluation jobs in Azure ML via `submit_job` / `get_job_status` against an eval
  dataset exported from the local evaluation API; import the resulting scores back into
  `EvalResultOut` rows.
- Keep the local evaluation path as the default — Azure ML is an optional scale-out, not a
  replacement.

## Tests

- Mocked tests only (`platform/backend/tests/`): `httpx` / credential access mocked; no live
  Azure calls. Gated live tests per `docs/TESTING.md` have not been run.

## Infra module

- None in V2. Azure ML workspace provisioning (Bicep `Microsoft.MachineLearningServices/workspaces`)
  would be a new module. Do not provision automatically — see
  `docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md` (compute is the dominant cost driver).

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.**

## Limitations

- Embeddings only: no chat provider over an ML endpoint exists yet.
- Managed endpoints bill for provisioned compute even idle — the cost profile doc's warnings apply.
- Prompt flow / evaluation jobs are not implemented; `submit_job` covers generic job submission.

## Exact commands

```bash
# Confirm the adapter exists
grep -n "class MLEndpointEmbeddingProvider\|def invoke_endpoint\|def submit_job" platform/backend/app/services/azure_ml.py

# Enable embeddings over an ML endpoint (platform/backend/.env)
# LLM_PROVIDER=azure_ml
# AZURE_ML_ENDPOINT_URL=https://<endpoint>.<region>.inference.ml.azure.com/score
# AZURE_ML_ENDPOINT_KEY=<key>
```
