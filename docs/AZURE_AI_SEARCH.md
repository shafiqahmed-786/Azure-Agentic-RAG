# Azure AI Search — Agentic RAG Studio V2

> Status (2026-12-04): **Implemented, live test not performed.** Search, indexing, deletion,
> hybrid search and semantic ranking are real code. **LIVE TEST NOT PERFORMED — no Azure
> subscription in this build environment.**

## What is implemented vs not

| Capability | Status |
| --- | --- |
| Vector search (`POST /indexes/{index}/docs/search`) | Implemented |
| Hybrid retrieval (vector + keyword text in one request) | Implemented (`query_text` + `vectorQueries`; semantic `queryType` when `AZURE_SEARCH_SEMANTIC_CONFIG` is set) |
| Indexing (`add_chunks`, `POST /indexes/{index}/docs/index`) | Implemented |
| Deletion (`delete_document`) | Implemented |
| Single-chunk update (`update_chunk`) | Implemented |
| Health check (`health_check()`, used by `/azure-health`) | Implemented |
| Index creation / schema management | **Not implemented** (the index must already exist with the expected fields) |
| Semantic ranker configuration | Implemented via `AZURE_SEARCH_SEMANTIC_CONFIG` (config name only — no management API) |

## Hybrid retrieval diagram (implemented shape)

```mermaid
flowchart LR
    Q([User query]) --> EMB[Embed query<br/>Azure OpenAI]
    EMB --> VEC[Vector + keyword search<br/>Azure AI Search<br/>vectorQueries + search text]
    VEC --> RRF[Reciprocal Rank Fusion<br/>local retrieval.py]
    Q --> BM25[BM25 keyword search<br/>local / pgvector]
    BM25 --> RRF
    RRF --> RERANK[Local heuristic reranker]
    RERANK --> ANS[ Grounded answer + citations]
```

The Azure leg is wired: `AzureSearchVectorStore.search` accepts `query_text` alongside the
embedding and requests semantic ranking when `AZURE_SEARCH_SEMANTIC_CONFIG` is set. The local
hybrid path (dense pgvector + BM25 + RRF in `platform/backend/app/services/retrieval.py`) remains
the default; the vector store is selected by `VECTOR_STORE` (`auto` | `pgvector` | `azure_search`).

## Source files

- `platform/backend/app/services/vectorstore.py` — `AzureSearchVectorStore` (`search`,
  `add_chunks`, `delete_document`, `update_chunk`, `health_check`), `get_vector_store()` factory.
- `platform/backend/app/config.py` — `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_KEY`, `AZURE_SEARCH_INDEX`.
- `platform/backend/app/routers/providers.py` — `azure_search` entry in `GET /api/v1/providers`.
- `platform/backend/app/services/retrieval.py` — local hybrid retrieval (dense + BM25 + RRF).

## API version

- **REST api-version `2024-07-01`** — verified in code
  (`platform/backend/app/services/vectorstore.py`, search URL). Used for
  `POST /indexes/{index}/docs/search` with a `vectorQueries` payload.
- Index field contract assumed by the code: fields `id`, `document_id`, `text`, `page_number`,
  `embedding` (vector field), and `@search.score` in the response.

## Config vars

| Variable | Purpose |
| --- | --- |
| `AZURE_SEARCH_ENDPOINT` | e.g. `https://<service>.search.windows.net` |
| `AZURE_SEARCH_KEY` | Admin or query API key. Secret — env only. |
| `AZURE_SEARCH_INDEX` | Index name containing the chunk documents |
| `AZURE_SEARCH_API_VERSION` | REST api-version, default `2024-07-01` |
| `AZURE_SEARCH_SEMANTIC_CONFIG` | Semantic configuration name (optional; enables semantic ranking) |
| `VECTOR_STORE` | `auto` \| `pgvector` \| `azure_search` — selects the store |

## Auth mechanism

API-key auth: header `api-key: <AZURE_SEARCH_KEY>`. The search path uses a single key for reads;
separate admin/query keys per environment are recommended in production (see
`docs/AZURE_SECURITY_AND_RBAC.md`). Managed identity / Entra ID auth is not implemented.

## Operations

- Search: posts `{vectorQueries: [{vector, k, fields: "embedding"}], select: "id,document_id,text,page_number"}`
  and maps each hit to `{chunk_id, document_id, text, score, page_number}`. Pass `query_text`
  for hybrid (keyword + vector) search; set `AZURE_SEARCH_SEMANTIC_CONFIG` for semantic ranking.
- Indexing: `add_chunks` uploads documents via `POST /indexes/{index}/docs/index`; `delete_document`
  removes a document's chunks; `update_chunk` upserts a single chunk.
- Status: `GET /api/v1/providers` reports `azure_search` configured/unconfigured; the V2
  `GET /api/v1/providers/azure-health` endpoint reports live health (key `ai_search`).

## Tests

- Mocked tests only (`platform/backend/tests/`); no live Azure AI Search calls. The store keeps
  a `last_search_body` test/debug hook (no secrets) for asserting the request body.

## Infra module

Upstream Bicep provisions the search service via `azuredeploy.bicep` (module `infra` in
`infra/main.bicep`); outputs `azureSearchName` are wired into the backend module. Preserved from
upstream; not re-validated for V2. No V2 index-creation script exists — the index schema is defined
only implicitly by the field list in `vectorstore.py`.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No search index was created or
queried from this build.

## Limitations

- No index creation / schema management: the index must be created out-of-band with fields `id`,
  `document_id`, `text`, `page_number`, `embedding` (vector field).
- No retry/timeout tuning beyond `httpx` defaults in the store (retry lives in the OpenAI
  provider's `_post_with_retry`, not here).
- Index schema drift risk: if the real index lacks `embedding` / `page_number`, search fails at
  runtime with no schema validation at startup.

## Exact commands

```bash
# Configure (platform/backend/.env)
AZURE_SEARCH_ENDPOINT=https://<service>.search.windows.net
AZURE_SEARCH_KEY=<admin or query key>
AZURE_SEARCH_INDEX=<index name>

# Verify status (backend running)
curl -s http://localhost:8000/api/v1/providers | python -m json.tool

# Confirm the write path exists in code
grep -n "def add_chunks\|def delete_document\|def health_check" platform/backend/app/services/vectorstore.py

# Run backend tests
cd platform/backend && python -m pytest -q
```
