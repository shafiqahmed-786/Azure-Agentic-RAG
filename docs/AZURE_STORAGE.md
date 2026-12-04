# Azure Storage — Agentic RAG Studio V2

> Status (2026-12-04): **Implemented, live test not performed.** `AzureBlobStorageProvider` is
> real code (Entra ID by default, account key as fallback); local disk remains the default.
> **LIVE TEST NOT PERFORMED — no Azure subscription in this build environment.**

## What is implemented vs not

| Capability | Status |
| --- | --- |
| Blob Storage for uploaded documents | Implemented (`AzureBlobStorageProvider`: upload/download/list/delete/metadata) |
| Blob-triggered ingestion | **Not implemented** (see `docs/AZURE_FUNCTIONS.md`) |
| Local file storage (`UPLOAD_DIR`) | Implemented (`LocalStorageProvider`, default) |
| Presigned / SAS upload URLs | Implemented as a narrow helper only: short-lived (15-min) read-only user-delegation SAS, returned separately, never persisted or embedded in results |
| Workspace-scoped blob paths | Implemented (`{workspace_id}/{document_id}/{filename}`) |

Uploads in this build default to local disk (`UPLOAD_DIR`, default `./uploads`). Blob Storage is
the multi-instance fix and is now wired as an alternative provider — selection is by
configuration, not by code change.

Uploads in this build are stored on local disk (`UPLOAD_DIR`, default `./uploads`) and served by
the backend. That is fine for local/Docker runs and wrong for multi-instance Azure hosting, where
instances do not share a disk — Blob Storage is the fix, and it is now implemented as
`AzureBlobStorageProvider`.

> Security note: the V2 SAS fix redacted 98 leaked SAS tokens from `notebooks/*.ipynb`
> (98 → 0 `sig=` occurrences, verified 2026-12-04). Any new SAS usage must be short-lived,
> container-scoped, and generated server-side — never committed. The storage provider's SAS
> helper follows this: 15-minute expiry, read-only, user-delegation. See `docs/SECURITY.md`.

## Source files

- `platform/backend/app/services/storage.py` — `StorageProvider` ABC (upload/download/list/
  delete/metadata, returning opaque ids only — never signed URLs), `LocalStorageProvider`,
  `AzureBlobStorageProvider` (`azure-storage-blob` imported lazily), `health_check()`.
- `platform/backend/app/config.py` — `AZURE_BLOB_ACCOUNT_URL`, `AZURE_BLOB_CONTAINER` (default
  `ragstudio`), `AZURE_BLOB_ACCOUNT_KEY`, `blob_configured` property.
- Local storage in use: `platform/backend/app/routers/documents.py`,
  `platform/backend/app/routers/ingestion.py`, `platform/backend/app/config.py` (`UPLOAD_DIR`,
  `MAX_UPLOAD_MB` — size limit enforced by the storage provider too).
- Health wiring: `platform/backend/app/routers/providers.py` (`/azure-health`, key `blob`).

## Config vars

| Variable | Purpose |
| --- | --- |
| `AZURE_BLOB_ACCOUNT_URL` | e.g. `https://<account>.blob.core.windows.net` (preferred; enables Entra ID auth) |
| `AZURE_BLOB_CONTAINER` | Container for uploads, default `ragstudio` |
| `AZURE_BLOB_ACCOUNT_KEY` | Account key — only when key auth is explicitly configured; Entra ID preferred. Secret — env/Key Vault only. |

## Auth mechanism

Managed identity (`DefaultAzureCredential`, lazy import) is the default; account-key auth only
when `AZURE_BLOB_ACCOUNT_KEY` is explicitly configured. SAS tokens, if ever used for direct
browser upload, must be generated server-side with minutes-long expiry and write-only,
container-scoped permissions — never account-level, never committed, never logged.

## Operations

- Upload flow: the storage provider stores the blob under the workspace-scoped path and returns
  an opaque id; the ingestion worker reads from the provider (local or Blob) instead of
  assuming local disk.
- Lifecycle: raw uploads in Hot tier; processed/archived blobs can tier to Cool after 30 days via a
  lifecycle policy. No lifecycle policy exists yet.
- Redundancy: LRS for dev, ZRS/GRS for production — chosen at provisioning time, not in code.

## Tests

- Mocked tests only (`platform/backend/tests/`); the `azure-storage-blob` client is lazily
  imported so tests run without the SDK. Gated live tests per `docs/TESTING.md` have not been run.

## Infra module

- None in V2. Upstream Bicep (`azuredeploy.bicep`) provisions a storage account for the legacy
  app; it is preserved, not V2-validated. A V2 storage module is owned by the infra agent.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No storage account was created.

## Limitations

- Blob-triggered ingestion (Functions) is not implemented; uploads still go through the API.
- No lifecycle policy is defined yet.
- The leaked SAS token history means any Blob work must be reviewed against `docs/SECURITY.md`
  before merge.

## Exact commands

```bash
# Confirm the Blob provider exists
grep -n "class AzureBlobStorageProvider\|class LocalStorageProvider" platform/backend/app/services/storage.py

# Enable Blob storage (platform/backend/.env)
# AZURE_BLOB_ACCOUNT_URL=https://<account>.blob.core.windows.net
# AZURE_BLOB_CONTAINER=ragstudio
```
