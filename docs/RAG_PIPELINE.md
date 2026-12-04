# RAG Pipeline

> Status: implemented in `platform/backend/app/services/` (chunking,
> extraction, retrieval, vectorstore) and covered by backend tests
> (BM25 / hybrid RRF / dedup / threshold). Defaults below are the real
> config defaults; they have not been benchmarked on this build and no
> retrieval quality number is claimed.

## Pipeline at a glance

```mermaid
flowchart LR
    subgraph Ingest [Ingestion — async, RQ worker]
        UP[Upload] --> PARSE[Parse by type]
        PARSE --> CHUNK[Chunk<br/>1000 chars / 200 overlap]
        CHUNK --> EMB[Embed<br/>provider embeddings]
        EMB --> STORE[(pgvector<br/>chunks + embeddings)]
    end
    subgraph Retrieve [Retrieval — per chat turn]
        Q[Query] --> EQ[Embed query]
        EQ --> ANN[pgvector ANN search<br/>top-k × 3 candidates]
        ANN --> RE[Heuristic reranker<br/>lexical / BM25-style]
        RE --> CTX[Top-k context<br/>+ citations]
        CTX --> LLM[LLM provider<br/>grounded answer]
    end
```

## Ingestion

### Supported types (planned)

| Extension | Parser | Notes |
| --- | --- | --- |
| `.pdf` | PDF text extraction (pypdf) | Page numbers kept as chunk metadata |
| `.txt`, `.md` | Plain text | Markdown headings kept as metadata where cheap |
| `.csv` | Row-group chunking | A row is never split across chunks; header row stored per chunk |
| `.json` | Text extraction from string values | Structure flattened; keys kept as metadata |
| `.docx` | Document text extraction | Paragraph-based |

Upload validation (size ≤ `MAX_UPLOAD_MB`, extension allow-list,
content sniffing) is specified in [`SECURITY.md`](SECURITY.md#upload-validation).
Rejected uploads fail fast with `415`/`413` and never reach the worker.

### Lifecycle

`queued → processing → indexed | failed`. The API returns `202` on upload
with the document id; the frontend polls
`GET /api/v1/documents/{id}`. On failure the document row stores
`error_message` (no stack traces, no secrets) and ingestion can be
retried with `POST /api/v1/documents/{id}/reindex` (frontend-verified
route name).
Re-ingestion deletes that document's chunks and re-inserts them in one
transaction, so a failed retry never leaves a half-indexed document.

### Chunking

- **Default:** 1000 characters, 200 overlap, for text-like sources.
- **CSV:** chunks are groups of rows (target ≈ chunk size); the header
  row is prepended to every chunk so each chunk is self-describing.
- **Metadata per chunk:** `document_id`, `knowledge_base_id`, `page`
  (PDF), `chunk_index`, `char_start`, `char_end`, `source_uri`.
- Chunking settings are overridable per knowledge base and per retrieval
  playground run — see [`API_REFERENCE.md`](API_REFERENCE.md#retrieval--playground).

### Embeddings

Provider-selected via `EMBEDDING_PROVIDER` (`mock` default). The mock
embedding provider returns deterministic vectors (local-hash based) so
ingestion and ANN search can be exercised without a key — **mock
embeddings are not semantic**; retrieval quality under mock is lexical
at best. With a real provider (Azure OpenAI / OpenAI / Ollama),
embeddings are semantic and `EMBEDDING_DIMENSIONS` must match the
model (default 1536). Changing the embedding model or dimension after
documents are indexed requires re-ingestion of the knowledge base.

## Retrieval

1. **Embed the query** with the same provider/model as ingestion.
2. **ANN search** in pgvector: cosine distance over the knowledge
   base's chunks, fetching `top_k × 3` candidates (default top-k 5 →
   15 candidates) so the reranker has room to reorder.
3. **Heuristic rerank** (local, no model): lexical/BM25-style scoring
   over query terms vs chunk text, with small boosts for title/page
   metadata matches. Returns the top `top_k`. This is **not** a
   cross-encoder — see
   [`AI_ENGINEERING_DECISIONS.md`](AI_ENGINEERING_DECISIONS.md#3-the-reranker-is-a-local-heuristic-not-a-cross-encoder).
4. **Context assembly:** chunks are concatenated up to
   `MAX_CONTEXT_CHARS` (default 12,000), in score order, each tagged
   with a citation id (`[1]`, `[2]`, …) that maps to `chunk_id`.
5. **Grounded generation:** the LLM prompt instructs the model to
   answer only from the provided context and to cite chunk ids. If no
   chunks score above the relevance floor, the answer says no relevant
   documents were found instead of answering from parametric knowledge.

### Retrieval playground

`POST /api/v1/retrieval/playground` runs steps 1–4 without generation,
returning the ranked chunks, scores and the exact context string that
would be sent to the LLM. It exists so chunk size, top-k and reranker
settings can be tuned against real data before changing knowledge-base
defaults. Playground runs are not stored as conversations.

## Quality notes (honest)

- **No retrieval benchmark ships with this repo.** The upstream
  datasets under `data/` (`books.zip` 54 MB, `cord19mini.zip` 43 MB,
  `friends_transcripts.zip`, `all-states-history.csv`) are preserved
  learning material; no measured hit-rate on them is claimed here.
- **Evaluation:** the intended measurement path is the evaluations API
  (`POST /api/v1/evaluations`) with a curated gold Q/A set — retrieval
  hit-rate (gold chunk in top-k) and groundedness scored separately.
  See [`TESTING.md`](TESTING.md#evaluation-harness).
- **Failure modes to expect:** paraphrase queries under mock embeddings
  (no semantics); answers straddling chunk boundaries (mitigated by
  overlap); tables split across chunks (mitigated by CSV row-group
  chunking, not solved for PDF tables).

## Upstream mapping

| Upstream | This edition |
| --- | --- |
| Notebooks 01, 02, 04 (load data, CSV, complex docs into Azure AI Search) | Ingestion pipeline into pgvector; Azure AI Search optional |
| Notebook 06 (First RAG) | Retrieval + grounded generation, as above |
| Notebook 03 (Querying AOAI) | Provider layer; mock default replaces AOAI-only |
| `common/utils.py` loaders | Parser stage of ingestion (planned) |
| Azure AI Search index | pgvector table `chunks` (`embedding vector(1536)`) |
