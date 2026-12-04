# Azure Security and RBAC — Agentic RAG Studio V2

> Status (2026-12-04): this document is the V2 Azure security posture — what is enforced in code
> today and what is a documented target. **LIVE TEST NOT PERFORMED — no Azure subscription in this
> build environment; no RBAC assignment was created or verified against Azure.**

## What is implemented vs not

| Control | Status |
| --- | --- |
| JWT auth + workspace RBAC (owner / admin / member / viewer) | Implemented (local platform RBAC) |
| Secrets from env only; never logged/returned/committed | Implemented |
| SAS token redaction (98 → 0 in notebooks) | Done 2026-12-04, verified |
| Secret scanner (`scripts/security/scan_secrets.py`) | In progress (infra agent) |
| Key Vault + managed identity | Implemented (secret resolution; vault not provisioned) |
| Entra ID sign-in for platform users | **Not implemented** |
| Azure RBAC role assignments | **Not implemented** — documented target |
| Network isolation (VNet, private endpoints) | **Not implemented** — documented target |

Companion docs: `docs/SECURITY.md` (full policy, incl. the `credentials.env` exclusion and the SAS
incident) and the root `SECURITY.md`.

## Identity / Key Vault diagram (target shape)

```mermaid
flowchart LR
    USER[Platform user] -->|JWT| API[FastAPI backend]
    API -->|RBAC: workspace roles| PG[(Postgres)]
    MI[Managed identity<br/>App Service] -->|Key Vault Secrets User| KV[(Key Vault)]
    MI -->|Cognitive Services User| AOAI[Azure OpenAI]
    MI -->|Search Index Data Reader| AZS[Azure AI Search]
    MI -->|Storage Blob Data Contributor| BLOB[Blob Storage]
    MI -->|Cosmos DB Built-in Data Contributor| CDB[Cosmos DB]
    DEV[Developer] -->|az login + RBAC| KV
```

## Platform RBAC (implemented)

Roles live in the application database (`platform/backend/app/models.py`, `app/security.py`,
`app/deps.py`): workspace owner / admin / member / viewer, plus a global admin flag
(`is_admin` / `role == "admin"`, used by the frontend admin page and the Azure settings form).
Enforcement is in the routers; the frontend hides admin UI but the backend is the authority.
See `docs/SECURITY.md` for the full policy.

## Azure RBAC (target — least privilege per service)

| Identity | Role | Scope |
| --- | --- | --- |
| Backend managed identity | Key Vault Secrets User | Key Vault |
| Backend managed identity | Cognitive Services User | Azure OpenAI account |
| Backend managed identity | Search Index Data Reader (+ Contributor only if indexing is added) | Azure AI Search |
| Backend managed identity | Storage Blob Data Contributor | Blob container |
| Backend managed identity | Cosmos DB Built-in Data Contributor | Cosmos DB account |
| Function managed identity | Storage Blob Data Reader | Upload container |
| Developer (human) | Key Vault Secrets User; Reader | Vault / resource group — no key-creation rights in prod |
| Pipeline identity | Contributor (deploy) via workload identity federation | Resource group |

Rules: no account-level SAS tokens; no shared keys in code, docs, or pipeline variables; no
standing Owner/Contributor for humans in production; break-glass access is time-boxed (PIM) and
audited.

## Auth mechanisms in code today

- **Azure OpenAI / AI Search:** API keys from env (`api-key` header). See `docs/AZURE_OPENAI.md`,
  `docs/AZURE_AI_SEARCH.md`.
- **Cosmos DB:** account key from env, lazy adapter. See `docs/AZURE_DATA_SERVICES.md`.
- **Platform users:** JWT access (30 min) + refresh (7 days), `SECRET_KEY`-signed; dev default
  `SECRET_KEY` is rejected in production (`ENV=production` raises unless it is set explicitly).
- **Frontend auth storage:** JWTs in `localStorage` (`ars_token` / `ars_refresh`) — a known XSS
  trade-off documented in `docs/ARCHITECTURE.md`. No Azure secrets are ever stored in
  `localStorage`; the Azure page handles metadata only.

## Secrets handling

- Configuration from environment variables only (`.env` locally, App Settings / Key Vault
  references in Azure). `.env` and `credentials.env` are git-ignored; `.env.example` holds
  placeholders only.
- `GET /api/v1/providers` and the V2 health endpoint return only `configured: true/false` — never
  key values or key prefixes.
- The upstream `credentials.env` (live Azure keys) was excluded from this project and its values
  are not reproduced anywhere; rotate those keys if they were ever real or shared.
- The SAS incident: 98 SAS tokens in `notebooks/*.ipynb` saved outputs were redacted to
  `<SAS_TOKEN_REDACTED>` (98 → 0 `sig=` occurrences, blob URLs preserved, notebooks validate).
  Lesson: generated notebook outputs are a secret-leak surface — the secret scanner covers them.

## Network and data protection (targets)

- Private endpoints for Key Vault, Postgres, and Blob in production; public network access off
  where the service supports it.
- TLS everywhere (Azure-managed); storage encryption is platform-managed by default.
- CORS: `CORS_ORIGINS` set to the frontend origin only in production (never `*`).
- Upload validation: file type/size checks in the backend (`test_upload_validation.py`); do not
  rely on the frontend alone.

## Tests

- Backend RBAC tests: `platform/backend/tests/test_rbac.py`, `test_auth.py`.
- Secret scanner: `scripts/security/scan_secrets.py` (run in CI; see `docs/AZURE_DEVOPS.md`).
- No Azure RBAC test exists — role assignments must be verified with
  `az role assignment list` after provisioning (see commands below).

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No role assignment, vault, or
identity was created or verified.

## Limitations

- API-key auth is the only Azure auth implemented; managed identity is a target, not a fact.
- No Entra ID sign-in: platform accounts are local (email/password + JWT).
- No network isolation in any current template; the upstream Bicep provisions public endpoints.

## Exact commands

```bash
# Verify the SAS redaction held
grep -o "sig=" notebooks/*.ipynb | wc -l   # expect 0

# Run the secret scanner (coordinator/infra-owned script)
python scripts/security/scan_secrets.py

# After provisioning (target — do not run without a subscription + approval)
# az role assignment create --assignee <backend-principal-id> \
#   --role "Key Vault Secrets User" --scope <vault-resource-id>
# az role assignment list --assignee <backend-principal-id> --all
```
