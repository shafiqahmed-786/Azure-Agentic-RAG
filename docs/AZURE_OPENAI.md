# Azure OpenAI — Agentic RAG Studio V2

> Status (2026-12-04): **Implemented, live test not performed.** The provider is real code
> (REST via `httpx`), exercised only against mocks. **LIVE TEST NOT PERFORMED — no Azure
> subscription in this build environment.** No live Azure OpenAI call was made and none is claimed.

## What is implemented vs not

| Capability | Status |
| --- | --- |
| Chat completions (REST) | Implemented |
| Embeddings (REST) | Implemented |
| Provider selection via `LLM_PROVIDER=azure_openai` | Implemented |
| Configured/unconfigured reporting (`GET /api/v1/providers`) | Implemented |
| Per-service health (`GET /api/v1/providers/azure-health`) | Implemented (backend router, verified) |
| Retry on transient failures | Implemented (exponential backoff, `Retry-After` honoured) |
| Streaming responses | **Not implemented** (SSE chat streams agent events, not model tokens) |
| Token usage / cost accounting | **Not implemented** (cost-per-1k-token estimates exist in config only) |
| Key Vault / managed-identity auth | **Not implemented** for the provider itself (API key from env only; Key Vault resolution exists as a separate service — see `docs/AZURE_KEY_VAULT.md`) |
| Structured output / function calling | **Not implemented** |

## Source files

- `platform/backend/app/services/providers.py` — `AzureOpenAIProvider` (chat), `AzureEmbeddingProvider`
  (embeddings), `get_chat_provider()` / `get_embedding_provider()` factories, `ProviderNotConfigured`.
- `platform/backend/app/config.py` — `AZURE_OPENAI_*` settings.
- `platform/backend/app/routers/providers.py` — `GET /api/v1/providers` status (no secrets returned).
- `platform/frontend/src/app/(app)/azure/page.tsx` — Azure OpenAI card on the Azure Integrations page.

## API version

- **api-version `2024-10-21`** for Azure OpenAI chat completions and embeddings — verified in
  this build: `AZURE_OPENAI_API_VERSION: str = "2024-10-21"` is the default in
  `platform/backend/app/config.py` (line 54), and `platform/backend/app/services/providers.py`
  builds request URLs from that setting (`_post_with_retry`). Override per environment with
  `AZURE_OPENAI_API_VERSION`.
- Endpoint shape (unchanged across these versions):
  `POST {endpoint}/openai/deployments/{deployment}/chat/completions?api-version={version}`
  `POST {endpoint}/openai/deployments/{deployment}/embeddings?api-version={version}`

## Config vars

| Variable | Purpose |
| --- | --- |
| `AZURE_OPENAI_ENDPOINT` | e.g. `https://<resource>.openai.azure.com` (no trailing path) |
| `AZURE_OPENAI_API_KEY` | API key. Secret — env only, never logged or returned. |
| `AZURE_OPENAI_CHAT_DEPLOYMENT` | Deployment name for chat (e.g. `gpt-4o`) |
| `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` | Deployment name for embeddings (e.g. `text-embedding-3-large`) |
| `LLM_PROVIDER` | Set to `azure_openai` to activate this provider |
| `CHAT_MODEL` / `EMBEDDING_MODEL` | Display/model names used by the settings view (not deployment names) |

## Auth mechanism

API-key auth: header `api-key: <AZURE_OPENAI_API_KEY>` on every request (REST, not the OpenAI Python
SDK — the backend deliberately uses `httpx` directly; see `docs/AI_ENGINEERING_DECISIONS.md`).
Managed identity / Entra ID (`DefaultAzureCredential`) is the documented production direction but is
**not implemented**. Keys must come from the environment or Key Vault (see `docs/AZURE_KEY_VAULT.md`);
never commit them — the upstream `credentials.env` leak is documented in `docs/SECURITY.md`.

## Operations

- Chat: `AzureOpenAIProvider` posts `{messages, temperature, max_tokens}` (defaults from the call
  site) and returns the assistant message text.
- Embeddings: `AzureEmbeddingProvider` posts `{input}` and returns the embedding vector, used by the
  retrieval pipeline to embed queries and chunks.
- Provider health is surfaced by `GET /api/v1/providers` (`azure_openai` entry with
  `configured` + `detail`) and by the V2 `GET /api/v1/providers/azure-health` endpoint (frontend
  Azure page); when unconfigured the UI shows **Unconfigured**.

## Tests

- Mocked tests only. The provider is exercised through `httpx` transport mocks in the backend test
  suite (`platform/backend/tests/`); no test calls a live Azure endpoint. Gated live tests (real
  endpoint, real key, skipped unless `AZURE_OPENAI_*` is set) are the documented pattern in
  `docs/TESTING.md` but are **not yet written** for this provider.
- Frontend: the Azure page renders the provider as Unknown when the health endpoint is absent.

## Infra module

Upstream Bicep provisions the account: `infra/main.bicep` → `infra/core/ai/cognitiveservices.bicep`
(module `openAi`, gated on `openAiHost == 'azure'`), with chat + embedding deployments. Preserved
from upstream; not re-validated for the V2 `platform/` layout. Do not apply without review.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** The provider has never been
called against a real Azure OpenAI resource from this build.

## Limitations

- No streaming: long answers are returned whole, so first-token latency equals full latency.
- No usage/cost reporting: token counts are not captured from responses.
- Deployment names are server-side config; the frontend settings form can only request them via
  `PUT /api/v1/providers/settings`, which applies session-only overrides and ignores keys it does
  not recognise (the response lists `ignored_keys`).

## Exact commands

```bash
# Configure (in platform/backend/.env — never commit)
LLM_PROVIDER=azure_openai
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com
AZURE_OPENAI_API_KEY=<from Azure portal or Key Vault>
AZURE_OPENAI_CHAT_DEPLOYMENT=gpt-4o
AZURE_OPENAI_EMBEDDING_DEPLOYMENT=text-embedding-3-large

# Smoke-test the provider status (backend running on :8000)
curl -s http://localhost:8000/api/v1/providers | python -m json.tool

# Run the mocked backend tests
cd platform/backend && python -m pytest -q -k provider
```
