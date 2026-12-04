# Azure DevOps — Agentic RAG Studio V2

> Status (2026-12-04): **Documentation only.** `.azure-pipelines/` exists in this repo but is
> **empty** — no pipeline is defined. **LIVE TEST NOT PERFORMED — no Azure subscription in this
> build environment.**

## What is implemented vs not

| Capability | Status |
| --- | --- |
| Azure Pipelines YAML (build / test / deploy) | **Not implemented** — directory empty |
| GitHub Actions CI | **Not verified in this build** (see note below) |
| `azd` manifest (`azure.yaml`) | Present (upstream), not V2-validated |
| Manual deploy scripts | Preserved upstream PowerShell under `infra/scripts/` (not V2-validated) |

## DevOps pipeline diagram (target shape)

```mermaid
flowchart LR
    PR[Pull request] --> CI[CI: backend pytest<br/>frontend tsc + lint + build]
    CI -->|green| MERGE[Merge to main]
    MERGE --> BUILD[Build images<br/>backend + frontend]
    BUILD --> SCAN[Secret scan<br/>scripts/security/scan_secrets.py]
    SCAN --> STAGE[Deploy to staging<br/>App Service]
    STAGE --> SMOKE[Smoke test<br/>register → chat with citation]
    SMOKE -->|pass| PROD[Deploy to production<br/>manual approval]
    PROD --> MON[Azure Monitor alerts]
```

## Source files

- `.azure-pipelines/` — empty directory (placeholder only).
- `azure.yaml` — azd manifest (upstream name `Azure-Cognitive-Search-Azure-OpenAI-Accelerator`),
  with `preup` / `preprovision` hooks running `infra/scripts/CreatePrerequisites.ps1` and
  `infra/scripts/CreateAppRegistration.ps1`.
- `infra/scripts/` — `CreateAppRegistration.ps1`, `CreatePrerequisites.ps1`,
  `UpdateSecretsInApps.ps1`, `loadenv.ps1` (upstream, PowerShell; not V2-validated).
- Secret scanner: `scripts/security/scan_secrets.py` (V2, coordinator-owned).
- CI-relevant commands live in `Makefile` (inspect before relying on it).

## Config vars

Pipelines must inject (never commit) the same variables as `.env.example` plus:

| Variable | Purpose |
| --- | --- |
| `AZURE_SERVICE_CONNECTION` | Service connection / workload identity federation for the pipeline |
| `AZURE_SUBSCRIPTION_ID` / `AZURE_RESOURCE_GROUP` | Deploy target |
| `AZURE_WEBAPP_NAME_BACKEND` / `AZURE_WEBAPP_NAME_FRONTEND` | App Service targets |

Use workload identity federation (OIDC) for the service connection — no long-lived service-principal
secrets in the pipeline. See `docs/AZURE_SECURITY_AND_RBAC.md`.

## Auth mechanism

- Pipeline → Azure: workload identity federation (recommended) or a service connection.
- Pipeline → container registry: ACR with the pipeline's managed identity; no admin credentials.
- Secrets in pipelines: variable groups backed by Key Vault, not inline values.

## Operations (target)

- CI on every PR: backend `python -m pytest -q`; frontend `npx tsc --noEmit`, `npm run lint`,
  `npm run build`; secret scan `python scripts/security/scan_secrets.py`. All three were green
  locally on 2026-12-04 (frontend verified by this build; backend suite owned by the coordinator).
- CD: build images, push to ACR, deploy backend then frontend to staging, run the smoke test,
  manual approval, then production.
- Rollback: re-deploy the previous image tag; the backend is stateless (state is in Postgres/Redis),
  so rollback is an image swap plus `alembic` compatibility care — never auto-rollback a migration.

## Tests

- No pipeline exists to test. The commands a pipeline would run are verified locally; the pipeline
  YAML itself is unwritten and untested.

## Infra module

- None for pipelines. `azure.yaml` is the azd entry point; it is upstream and unvalidated for V2.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No pipeline has run against Azure.

## Limitations

- No CI/CD exists at all in this build — deploys are manual.
- `azure.yaml` still carries the upstream application name and hooks that assume the legacy layout.
- The upstream PowerShell scripts under `infra/scripts/` assume the legacy app registration flow
  and have not been reviewed for V2.

## Exact commands

```bash
# Confirm the pipeline directory is empty
ls -la .azure-pipelines/

# Commands a future pipeline must run (verified locally)
cd platform/backend && python -m pytest -q
cd platform/frontend && npx tsc --noEmit && npm run lint && npm run build
python scripts/security/scan_secrets.py

# azd (only after infra review; do not run speculatively)
# azd up
```
