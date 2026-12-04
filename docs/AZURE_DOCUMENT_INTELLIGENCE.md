# Azure Document Intelligence — Agentic RAG Studio V2

> Status (2026-12-04): **Implemented, live test not performed.** The `azure_di` parser is real
> code, gated on `DOCUMENT_PARSER=azure_di`. **LIVE TEST NOT PERFORMED — no Azure subscription
> in this build environment.**

## What is implemented vs not

| Capability | Status |
| --- | --- |
| Layout / OCR extraction for scanned PDFs | Implemented (`AzureDocumentIntelligenceParser`, `prebuilt-layout`) |
| Prebuilt models (`prebuilt-layout`, `prebuilt-read`, `prebuilt-document`) | `prebuilt-layout` implemented; others not wired |
| Table / figure extraction | Implemented via layout result mapping (tables as page text) |
| Wiring into the ingestion pipeline | Implemented — parser selected by `DOCUMENT_PARSER`; failures fall back to local extraction with an `azure_di_error` marker |

Current extraction in this build is local by default (`DOCUMENT_PARSER=local`,
`platform/backend/app/services/parsers.py`); setting `DOCUMENT_PARSER=azure_di` routes PDF/DOCX/
image files to Document Intelligence.

## Ingestion diagram (implemented shape)

```mermaid
flowchart LR
    UP[Upload PDF] --> ROUTE{Text layer?}
    ROUTE -->|yes| LOCAL[Local extraction<br/>parsers.py]
    ROUTE -->|no / scanned| DI[Azure Document Intelligence<br/>prebuilt-layout]
    DI --> CHUNK[Chunking<br/>chunking.py]
    LOCAL --> CHUNK
    CHUNK --> EMB[Embed<br/>Azure OpenAI]
    EMB --> STORE[(pgvector / Azure AI Search)]
```

The parser is chosen by `DOCUMENT_PARSER` (`local` | `azure_di`); with `azure_di`, PDF/DOCX/PNG/
JPG/TIFF files go to the service and the result is mapped to the local page schema. On service
failure the pipeline falls back to local extraction and marks the page metadata with
`azure_di_error` (never silently drops pages).

## Source files

- `platform/backend/app/services/parsers.py` — `AzureDocumentIntelligenceParser` (name
  `azure_di`), `select_parser()` routing, fallback with `azure_di_error` metadata.
- `platform/backend/app/config.py` — `AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT`,
  `AZURE_DOCUMENT_INTELLIGENCE_KEY`, `AZURE_DOCUMENT_INTELLIGENCE_API_VERSION` (default
  `2024-11-30`), `DOCUMENT_PARSER`, `document_intelligence_configured` property.
- Local extraction it extends: `platform/backend/app/services/extraction.py`,
  `platform/backend/app/services/chunking.py`, `platform/backend/app/worker.py` (RQ ingestion jobs).

## Config vars

| Variable | Purpose |
| --- | --- |
| `AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT` | e.g. `https://<resource>.cognitiveservices.azure.com` |
| `AZURE_DOCUMENT_INTELLIGENCE_KEY` | API key. Secret — env only. |
| `AZURE_DOCUMENT_INTELLIGENCE_API_VERSION` | REST api-version, default `2024-11-30` |
| `DOCUMENT_PARSER` | `local` (default) \| `azure_di` |

## Auth mechanism

API-key auth (`Ocp-Apim-Subscription-Key`) via direct REST (no `azure-ai-formrecognizer` SDK
dependency). Managed identity is the recommended production direction — see
`docs/AZURE_SECURITY_AND_RBAC.md` — but is not implemented for this parser.

## Operations

- `POST {endpoint}/documentintelligence/documentModels/prebuilt-layout:analyze?api-version=...`
  with the file bytes, then poll the `operation-location` URL until `succeeded`.
- The returned content is mapped to the local page schema (`text`, `page_number`,
  `document_id`) so downstream chunking, embedding and citation rendering are unchanged.
- Fallback: if the service is unconfigured or errors, local extraction runs and the page
  metadata carries `azure_di_error`.

## Tests

- Mocked tests only (`platform/backend/tests/`); no live Azure calls. Assert the analyze/poll
  mapping and the local-extraction fallback; a gated live test (real endpoint + key, skipped
  unless `AZURE_DOCUMENT_INTELLIGENCE_*` is set) follows the pattern in `docs/TESTING.md` but
  has not been run.

## Infra module

- None in V2. Upstream Bicep (`infra/core/ai/cognitiveservices.bicep`) provisions an Azure OpenAI
  account, not a Document Intelligence resource; a new module would be needed. Do not provision
  automatically — see `docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** Nothing about Document
Intelligence has been exercised from this build.

## Limitations

- Only `prebuilt-layout` is wired; `prebuilt-read` / `prebuilt-document` are not.
- Cost: Document Intelligence is pay-per-page; the routing rule (text layer → local, via the
  parser selection) exists to control that, but a scanned PDF still bills per page.
- Latency: analyze + poll is asynchronous and slower than local extraction; ingestion jobs must
  tolerate multi-minute runs.

## Exact commands

```bash
# Confirm the parser exists
grep -n "class AzureDocumentIntelligenceParser\|DOCUMENT_PARSER" platform/backend/app/services/parsers.py platform/backend/app/config.py

# Enable it (platform/backend/.env) — requires a real endpoint + key
# DOCUMENT_PARSER=azure_di
# AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT=https://<resource>.cognitiveservices.azure.com
# AZURE_DOCUMENT_INTELLIGENCE_KEY=<key>
```
