# Azure Key Vault — Agentic RAG Studio V2

> Status (2026-12-04): **Implemented, live test not performed.** `keyvault.py` resolves secrets
> with env-vars-wins fallback and a TTL cache; `SecretClient` is lazily imported.
> **LIVE TEST NOT PERFORMED — no Azure subscription in this build environment.**

## What is implemented vs not

| Capability | Status |
| --- | --- |
| Reading secrets from Key Vault at runtime | Implemented (`get_secret` / `resolve_secret`, TTL cache) |
| Env-var fallback (env wins, Key Vault only when the env var is empty) | Implemented |
| Key Vault references in App Service settings | **Not implemented** (documented target — no code change needed when used) |
| Managed-identity auth to Key Vault | Implemented via lazy `DefaultAzureCredential` |
| Secret rotation | **Not implemented** as automation (manual: rotate in Azure, restart backend) |

Key Vault is the documented production target for every secret the backend currently reads from
environment variables. The resolution layer is wired; the vault itself is not provisioned in
this build.

## Identity / Key Vault diagram (target shape)

```mermaid
flowchart LR
    MI[Managed identity<br/>App Service / AKS pod] -->|RBAC: Key Vault Secrets User| KV[(Azure Key Vault)]
    KV -->|secret: AZURE_OPENAI_API_KEY| API[FastAPI backend]
    KV -->|secret: AZURE_SEARCH_KEY| API
    KV -->|secret: SECRET_KEY| API
    KV -->|secret: DATABASE_URL| API
    DEV[Local developer] -->|az login + RBAC| KV
    API -.->|today: env vars only| ENV[(.env / App Settings)]
```

## Source files

- `platform/backend/app/services/keyvault.py` — `get_secret(name, client=...)` (injectable client
  for tests), `resolve_secret` (env wins, Key Vault fallback), `validate_key_vault_config()`
  (used by `/azure-health`, key `key_vault`), in-memory TTL cache. `SecretClient` /
  `DefaultAzureCredential` are imported lazily, so the module imports fine without
  `azure-identity` / `azure-keyvault-secrets` installed.
- Secrets currently read from env: `platform/backend/app/config.py` (pydantic-settings;
  `AZURE_OPENAI_API_KEY`, `AZURE_SEARCH_KEY`, `AZURE_COSMOSDB_KEY`, `SECRET_KEY`, `TAVILY_API_KEY`,
  `OPENAI_API_KEY`).

## Config vars

| Variable | Purpose |
| --- | --- |
| `AZURE_KEY_VAULT_URL` | e.g. `https://<vault>.vault.azure.net/` — empty means plain env-var behaviour |

Secret names in the vault should match the env-var names (`AZURE_OPENAI_API_KEY`, etc.) so the
config layer needs no renaming.

## Auth mechanism

- Azure: system-assigned managed identity on the App Service / AKS workload, granted the
  **Key Vault Secrets User** role on the vault (RBAC model, not vault access policies);
  `DefaultAzureCredential` resolves the chain (lazy import in `keyvault.py`).
- Local dev: `az login` + the same RBAC grant for the developer's Entra ID identity.
- Never use the vault's access keys / service-principal secrets committed anywhere; the upstream
  `credentials.env` leak (see `docs/SECURITY.md`) is exactly the failure this prevents.

## Operations

- Runtime resolution: `resolve_secret` checks the env var first; only when it is empty and
  `AZURE_KEY_VAULT_URL` is set does it call Key Vault (result cached with a TTL).
- App Service: Key Vault references in app settings
  (`@Microsoft.KeyVault(SecretUri=https://<vault>.vault.azure.net/secrets/AZURE-OPENAI-API-KEY/)`)
  — the platform resolves them at runtime; no code change needed.
- AKS: Secrets Store CSI driver with the Key Vault provider, syncing to Kubernetes Secrets.
- Rotation: rotate keys in Azure first, then update the vault; the backend picks up the new value
  on restart (App Service references) or secret sync (AKS). Rotating `SECRET_KEY` invalidates all
  JWT sessions — expected, and the recovery step if it leaks.

## Tests

- Mocked tests only (`platform/backend/tests/`): injectable `SecretClient` lets tests assert
  secret names and the env-var fallback order without Azure. Gated live tests per
  `docs/TESTING.md` have not been run.

## Infra module

- None in V2. A Key Vault module (`Microsoft.KeyVault/vaults`, RBAC enabled, purge protection on
  for production) would be new Bicep. Do not provision automatically.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No vault was created.

## Limitations

- No vault is provisioned in this build; production today would still put keys in App Service
  settings as plain values unless a vault is created and `AZURE_KEY_VAULT_URL` is set.
- Key Vault references add a startup dependency: if the vault or identity is misconfigured, the
  app fails to start — verify with the health endpoint after any change.
- Rotation is manual; no automated rotation is implemented.

## Exact commands

```bash
# Confirm the Key Vault integration exists
grep -n "def get_secret\|def resolve_secret\|def validate_key_vault_config" platform/backend/app/services/keyvault.py

# Enable it (platform/backend/.env)
# AZURE_KEY_VAULT_URL=https://<vault>.vault.azure.net/
```
