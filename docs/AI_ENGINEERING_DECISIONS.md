# AI Engineering Decisions

Records the deliberate engineering choices of this edition, why they were
made, and what they cost. Each decision states its status honestly:
**implemented** (in the contract / intended code), **planned** (not yet
verifiable in a file), or **explicit limitation**.

## 1. Mock LLM provider is the default

- **Decision:** `LLM_PROVIDER=mock` unless configured otherwise.
- **Why:** the upstream accelerator cannot run at all without Azure keys;
  a new user (or CI) should be able to boot the stack, upload a document,
  and see a grounded, cited answer with zero paid services and zero
  network egress to an LLM vendor.
- **Cost:** mock answers are deterministic text assembled from retrieved
  chunks. They prove the pipeline works; they do not demonstrate answer
  quality. Any quality claim must come from running a real provider and
  measuring it — none is claimed in this repo.
- **Status:** planned (provider interface per contract).

## 2. pgvector is the default vector store; Azure AI Search is optional

- **Decision:** one Postgres database holds both application data and
  embeddings (pgvector `vector` columns, IVFFlat/HNSW per
  [`DATABASE_SCHEMA.md`](DATABASE_SCHEMA.md)).
- **Why:** upstream required Azure AI Search, CosmosDB and Azure SQL
  before anything worked. A single required datastore makes local dev,
  tests and small deployments tractable, and keeps chunks, embeddings
  and metadata in one transaction.
- **Cost:** pgvector is a good single-node store, not a managed search
  service — no built-in hybrid search, no managed scaling story, and
  embedding-dimension changes require a migration. Azure AI Search
  remains available for deployments that need it.
- **Status:** planned.

## 3. The reranker is a local heuristic, not a cross-encoder

- **Decision:** reranking scores candidates with a lexical/BM25-style
  heuristic over the query and chunk text (term overlap, field boosts),
  computed in-process with no model download.
- **Why:** a cross-encoder would add a heavyweight model dependency
  (transformers + torch) to every deployment and to CI, for a gain that
  has not been measured on this project's data. The heuristic is fast,
  dependency-free and deterministic.
- **Cost (stated plainly):** it cannot judge semantic relevance the way
  a cross-encoder can. It fixes obvious ordering mistakes (exact-term
  matches ranked below near-misses); it will miss paraphrase-level
  relevance. Retrieval quality therefore depends mostly on the embedding
  model and chunking. Do not describe this component as "AI reranking"
  or a cross-encoder anywhere — in docs, UI copy or marketing.
- **Status:** planned; labelled as a heuristic everywhere it appears.

## 4. Chunking: fixed-size with overlap, per document type

- **Decision:** default 1000 characters / 200 overlap for text-like
  sources; CSV rows are chunked row-group-wise so a row is never split
  across chunks; PDF pages keep page numbers as chunk metadata.
- **Why:** the upstream notebooks used LangChain splitters with similar
  defaults; keeping them preserves comparability with the lessons, and
  overlap reduces the "answer straddles a boundary" failure.
- **Cost:** fixed-size chunking can split tables and lists mid-structure.
  The retrieval playground exists so these settings can be tuned per
  knowledge base before committing.
- **Status:** planned; see [`RAG_PIPELINE.md`](RAG_PIPELINE.md).

## 5. Supervisor routing with a deterministic fallback

- **Decision:** the supervisor classifies each query (DocSearch, SQL,
  CSV, Web, API) and routes to one specialist agent; if classification
  confidence is low or the chosen agent errors, it falls back to
  DocSearch over the active knowledge base rather than failing.
- **Why:** upstream's LangGraph supervisor had the same shape; the
  fallback keeps the product usable when routing is uncertain, and the
  fallback is recorded in the agent-run trace so it is visible, not
  silent.
- **Cost:** fallback answers may be weaker than a correct specialist
  answer. The trace + analytics exist to measure how often fallback
  happens.
- **Status:** planned; see [`AGENT_ORCHESTRATION.md`](AGENT_ORCHESTRATION.md).

## 6. Citations are mandatory, not optional

- **Decision:** every assistant message stores the chunk ids it was
  grounded in, and the chat stream emits a `citation` SSE event per
  cited chunk. A response with no retrieved chunks says so explicitly
  instead of presenting an uncited answer as grounded.
- **Why:** the upstream value proposition was "answers with source
  references". Making citations structural (stored, streamed, rendered)
  prevents silent hallucination-by-omission.
- **Cost:** more payload per message; the frontend must render citations.
- **Status:** planned (contract).

## 7. SQL agent is read-only by construction

- **Decision:** only statements beginning with `SELECT` or `WITH`
  (after stripping comments/whitespace) are executed, against a
  read-only connection; multi-statement input is rejected.
  See [`SECURITY.md`](SECURITY.md#sql-agent-read-only-validation).
- **Why:** an agent that turns natural language into SQL must never be
  able to mutate data, whatever the model outputs.
- **Cost:** legitimate write use-cases are out of scope for the SQL agent.
- **Status:** planned (contract); validation rule is specified, not yet
  verified against code.

## 8. Ingestion is asynchronous (RQ), never inline

- **Decision:** uploads return `202` immediately; chunking/embedding
  runs in the worker.
- **Why:** embedding a 50 MB PDF inline would time out HTTP requests and
  block the API. Async ingestion gives a pollable status and a retry
  point.
- **Cost:** users must handle the `queued → processing → ready | failed`
  lifecycle in the UI; ingestion latency is a queue-depth function.
- **Status:** planned (contract).

## 9. Evaluations measure retrieval before generation

- **Decision:** the evaluation harness scores retrieval hit-rate
  (gold chunk in top-k) and groundedness (answer tokens attributable to
  cited chunks) separately, before any overall "quality" score.
- **Why:** conflating retrieval and generation failures makes debugging
  impossible; the upstream RAG lessons show the same split in practice.
- **Cost:** requires gold Q/A sets with known supporting chunks — the
  user must curate them; no gold sets ship with this repo.
- **Status:** planned (contract). No evaluation numbers are claimed.

## 10. What was deliberately NOT built

- No fine-tuning pipeline, no RLHF, no model training.
- No cross-encoder reranker (see #3).
- No managed Azure deployment automation beyond the preserved upstream
  Bicep (`infra/`) — Azure deployment is documented, not re-automated.
- No multi-tenant billing, no usage quotas beyond per-workspace roles.
- No PII redaction in ingestion — users must not upload sensitive data
  they are not entitled to process; see [`SECURITY.md`](SECURITY.md).

## 11. Provider abstraction: one interface, REST adapters, no SDK lock-in (V2)

- **Decision:** LLM and embedding providers implement a single `LLMProvider` / `EmbeddingProvider`
  interface (`platform/backend/app/services/providers.py`); Azure OpenAI, OpenAI-compatible and
  Ollama are thin adapters over direct `httpx` REST calls, not vendor SDKs. The Azure OpenAI
  adapter uses api-version `2024-10-21` (V2 target; the V1 code used `2024-02-01` — see
  `AZURE_OPENAI.md` for the verification note). Azure AI Search is likewise direct REST
  (api-version `2024-07-01`, `platform/backend/app/services/vectorstore.py`).
- **Why:** REST keeps the dependency surface minimal (no `azure-*` SDKs in
  `platform/backend/requirements.txt`), makes every request inspectable in code, and makes the
  mock provider a drop-in replacement for tests. The `requirements.txt` does contain
  `langchain-openai` / `openai` for the preserved upstream code — the new platform does not
  import them.
- **Cost:** no SDK conveniences — streaming, usage accounting and structured output must be
  built by hand, and none of them exist yet (retry + backoff are implemented in
  `_post_with_retry`). A future SDK migration would touch exactly two classes.
- **Status:** implemented (providers + vector store), live test not performed.

## 12. `platform/` is a plain directory, not a Python package (V2)

- **Decision:** keep the `platform/` directory name. It is not a Python package; the backend runs
  from `platform/backend` with `app.*` imports and no code does `import platform`, so there is no
  stdlib shadowing. Renaming would be a disruptive, low-value change.
- **Why:** the name was questioned during V2 (collision with the stdlib `platform` module);
  inspection showed no collision in practice.
- **Status:** decided 2026-12-04, recorded in `IMPLEMENTATION_PROGRESS.md`.

## 13. REST vs SDK for Azure services (V2)

- **Decision:** where an Azure integration exists (OpenAI, AI Search, Cosmos DB, Document
  Intelligence, ML, Blob, Key Vault, Azure SQL, Monitor), it uses direct REST or a lazy-import
  adapter — no Azure SDK is a required dependency of the platform backend. The adapters that
  need an SDK (`azure-storage-blob`, `azure-keyvault-secrets`, `azure-identity`, `azure-cosmos`,
  `azure-monitor-opentelemetry`) import it lazily, so the backend starts and tests run without
  them installed.
- **Why:** adding SDKs as hard dependencies bloats the install and makes local runs depend on
  Azure libraries. Lazy imports keep the mock-first local path dependency-free while the real
  adapters stay available when configured.
- **Status:** implemented as a rule; see `AZURE_CAPABILITY_MATRIX.md` for the per-service state.

## 14. Mock-first testing; live Azure tests are gated and opt-in (V2)

- **Decision:** every Azure test runs against mocks by default (httpx transport mocks, fixture
  responses). A live test may only run when the corresponding `AZURE_*` variables are set, must
  skip otherwise, must never run in CI by default, and must not assert on billed usage. See
  [`TESTING.md`](TESTING.md#mocked-azure-tests-and-gated-live-tests-v2).
- **Why:** the build environment has no Azure subscription, and CI must stay free and hermetic.
  A test that needs a live service is a manual verification step, not a gate.
- **Cost:** mocked tests cannot catch API-version drift or real service behaviour — that is what
  the gated live tests and the post-deploy smoke test are for.
- **Status:** implemented as a rule; mocked Azure tests exist in `platform/backend/tests/`;
  gated live tests are not yet written for most services.

## Decision log

| Date | Decision | Status |
| --- | --- | --- |
| 2026-12-03 | Mock provider default; pgvector default; heuristic reranker; async ingestion; mandatory citations; read-only SQL agent | Planned (contract) — to be verified against `platform/backend` once built |
| 2026-12-04 | Provider abstraction over REST (no SDK lock-in); `platform/` naming kept; mock-first testing with gated live Azure tests | Implemented as rules; live Azure tests not performed (no subscription) |
