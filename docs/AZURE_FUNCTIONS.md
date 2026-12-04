# Azure Functions — Agentic RAG Studio V2

> Status (2026-12-04): **Documentation only.** No Function App exists in this build.
> **LIVE TEST NOT PERFORMED — no Azure subscription in this build environment.**

## What is implemented vs not

| Capability | Status |
| --- | --- |
| Blob-triggered ingestion | **Not implemented** |
| Timer-triggered maintenance (cleanup, re-index) | **Not implemented** |
| HTTP-triggered ingestion webhook | **Not implemented** |
| Function App project / host config | **Not implemented** |

Ingestion in this build is synchronous-to-queue only: upload → FastAPI stores the file → an RQ job
runs in `platform/backend/app/worker.py` (Redis-backed). Functions would replace the polling/worker
leg with events; they are an optional, event-driven profile (see
`docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`).

## Functions event flow (target shape)

```mermaid
flowchart LR
    UP[Upload to Blob<br/>raw documents] --> EV[Blob created event]
    EV --> FUNC[Function: blob trigger<br/>ingest-document]
    FUNC --> API[POST /api/v1/documents<br/>backend ingestion]
    API --> Q[(Redis / RQ queue)]
    Q --> WK[Worker: extract → chunk → embed → index]
    WK --> DONE[Document status = indexed]
    FUNC -.->|on failure| DLQ[Dead-letter queue<br/>+ alert]
```

A timer trigger variant (`0 0 2 * * *`, nightly) would run orphan cleanup and re-index checks
instead of a long-running worker.

## Source files

- None — no `function_app.py`, `host.json`, or Functions project exists in this repo.
- Code to be reused when implementing: `platform/backend/app/services/extraction.py`,
  `platform/backend/app/services/chunking.py`, `platform/backend/app/services/providers.py`
  (embeddings), `platform/backend/app/services/vectorstore.py`.

## Config vars (planned — no code reads them yet)

| Variable | Purpose |
| --- | --- |
| `AZURE_FUNCTIONS_INGEST_URL` | HTTP trigger URL if the HTTP variant is used |
| `AZURE_FUNCTIONS_KEY` | Function key. Secret — env/Key Vault only. |
| `AZURE_BLOB_CONNECTION_STRING` | Storage account for the blob trigger |
| `AZURE_BLOB_CONTAINER` | Container watched by the trigger (`raw-documents`) |

## Auth mechanism (target)

Function keys or Entra ID (managed identity) for the HTTP trigger; the blob trigger uses the
storage account connection / managed identity with the `Storage Blob Data Reader` role. The
Function calls the backend with a service credential, not a user JWT — scope it to a dedicated
ingestion identity with least privilege (see `docs/AZURE_SECURITY_AND_RBAC.md`).

## Operations (target)

- Trigger on blob create in the upload container; function validates file type/size (same rules as
  `platform/backend/app/services/extraction.py` / upload validation tests), then calls the backend
  ingestion endpoint or enqueues directly.
- Idempotency: key on blob name + etag; duplicate events must not double-ingest.
- Dead-lettering: poison blobs go to a `poison` container and raise an Azure Monitor alert; never
  silently drop a document.
- Cold start: use a Premium plan (or Flex Consumption) if ingestion latency matters; Consumption
  cold starts of several seconds are acceptable for background ingestion.

## Tests

- None yet. When implemented: mocked trigger tests (blob event → backend call), idempotency tests,
  dead-letter tests; gated live tests per `docs/TESTING.md`.

## Infra module

- None in V2. A Function App module (`Microsoft.Web/sites`, kind `functionapp`) would be new Bicep.
  Do not provision automatically.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.**

## Limitations

- Entirely unimplemented; the RQ worker remains the only ingestion path.
- Event-driven ingestion changes the failure surface (duplicate delivery, ordering, poison
  messages) — the idempotency and dead-letter rules above are requirements, not optional polish.

## Exact commands

```bash
# Confirm no Functions project exists
find . -name "host.json" -o -name "function_app.py" | grep -v node_modules || echo "no Functions project"

# When implementing (Azure Functions Core Tools)
# func init ingest-functions --python
# func new --name ingest-document --template "Azure Blob Storage trigger"
```
