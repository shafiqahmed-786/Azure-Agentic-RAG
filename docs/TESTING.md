# Testing

> Test outcomes for this build are recorded in
> [`IMPLEMENTATION_REPORT.md`](../IMPLEMENTATION_REPORT.md) and
> [`PROJECT_CHANGELOG.md`](PROJECT_CHANGELOG.md): backend pytest
> **51 passed** (mock provider, no paid keys), frontend `tsc --noEmit`,
> ESLint and `npm run build` all green, plus a live smoke test of the
> assembled app. Re-run the suites yourself after any change and record
> real numbers — do not copy numbers from this document.

## How to run

```bash
make backend-test     # cd platform/backend && python -m pytest -q
make frontend-check   # cd platform/frontend && npm run typecheck && npm run lint
```

Backend tests are pytest; frontend checks are `tsc --noEmit` plus the
configured linter (verified present in the frontend: `package.json`
scripts `typecheck` and `lint`, `next lint`). Both must pass before a
merge in CI (planned — no CI workflow ships in this edition).

## Backend test strategy (implemented — see IMPLEMENTATION_REPORT.md)

| Layer | What to test | How |
| --- | --- | --- |
| Unit — reranker | Heuristic scoring orders exact-term matches above near-misses; deterministic for the same input | pytest, no DB, no network |
| Unit — chunking | 1000/200 defaults; CSV rows never split; page metadata kept | pytest, fixture files |
| Unit — SQL validation | `SELECT`/`WITH` pass; `INSERT`/`DROP`/multi-statement rejected; comment-prefix bypass rejected | pytest, table-driven |
| Unit — SSRF guard | Private/loopback/metadata IPs rejected, including via redirect | pytest, mocked resolver |
| Unit — auth | bcrypt verify, JWT encode/decode, expiry enforced | pytest |
| API — auth flow | Register → login → `/me` → refresh → protected route 401 without token | FastAPI `TestClient`, throwaway Postgres (or sqlite where pgvector is not needed) |
| API — RBAC | Viewer cannot upload; non-member cannot read a workspace's KB; admin cannot delete workspace | TestClient + seeded users |
| API — chat (mock) | `POST /api/v1/workspaces/{id}/chat` returns citations; `POST .../chat/stream` emits `agent_start → agent_end → token → citation → done` in order | TestClient, mock provider |
| API — ingestion | Upload → `201` + `queued`; worker processes fixture → `indexed` + chunks exist | TestClient + RQ in burst mode / direct job call |
| API — legacy shims | `/invoke`, `/batch`, `/stream` accept upstream `{user_input}` and return `{answer, trace_id, ...}` | TestClient |
| Retrieval | pgvector ANN returns the seeded chunk for an exact-phrase query | pytest, test Postgres + pgvector |

**Test isolation:** tests that need Postgres use a dedicated test
database (created per run, dropped after); tests that need Redis use a
separate DB index. The mock provider is the default in tests — no test
may require a paid LLM key or network access. Tests that exercise a
real provider are opt-in (env-gated, skipped by default).

## Frontend checks (implemented)

- `npm run typecheck` (`tsc --noEmit`) — must be clean.
- `npm run lint` — must be clean.
- Component tests for the chat stream renderer (SSE event ordering,
  citation rendering) are recommended; no framework is mandated here —
  record the choice in the frontend README when it is made.

## Evaluation harness

Evaluation runs are created with
`POST /api/v1/workspaces/{id}/evaluations/runs` (`{dataset_id, config: {}}`)
and read back with `GET .../runs/{run_id}/results` (see
[`API_REFERENCE.md`](API_REFERENCE.md#evaluations--apiv1workspacesworkspace_idevaluations)).
Rules:

- Gold sets are curated by a human and stored as evaluation items;
  **no gold set ships with this repo**, and no hit-rate is claimed.
- Report retrieval and generation scores separately — a bad answer
  with good retrieval is a generation problem, not a retrieval one.
- Re-run the same gold set after any change to chunking, embeddings,
  top-k or the reranker; record the numbers with the date, provider
  and settings in the changelog.

## Mocked Azure tests and gated live tests (V2)

**Rule: no test may require a live Azure service or a paid key.** Azure provider tests run
against mocks by default:

- Azure OpenAI chat/embeddings: `httpx` transport mocks returning canned completions/embeddings;
  assert request URL (including `api-version`), headers (`api-key`, never the real key — use a
  placeholder), and response mapping. A `ProviderNotConfigured` test asserts the missing-env
  error path.
- Azure AI Search: mocked `POST /indexes/{index}/docs/search` returning canned hits; assert the
  field mapping (`id`, `document_id`, `text`, `page_number`, `@search.score`). Mocked
  `POST /indexes/{index}/docs/index` for `add_chunks` and the delete path; assert the request
  body shape. The Azure test files are `test_azure_search.py`, `test_azure_providers.py`,
  `test_azure_config.py`, `test_azure_parsers.py`, `test_azure_storage_keyvault.py`,
  `test_azure_ml_sql_cosmos.py`, `test_azure_telemetry_health.py` (all mocked, no live calls).
- Cosmos DB: `cosmos_configured()` false when any of the four vars is missing; the lazy import
  means the unconfigured path is testable without `azure-cosmos` installed.
- Frontend Azure page: renders all eleven services as Unknown when
  `GET /api/v1/providers/azure-health` 404s; renders configured/healthy states from a mocked
  response; the admin settings form is disabled for non-admins and shows the
  "endpoint unavailable" state when the settings endpoint 404s. Verified by build, not by a
  component test suite (no frontend test framework is mandated yet).

**Gated live tests** (opt-in, skipped by default, never in CI):

```python
import os, pytest
pytestmark = pytest.mark.skipif(
    not os.environ.get("AZURE_OPENAI_ENDPOINT"), reason="needs live Azure OpenAI")
```

A gated live test must: use a real endpoint + key from env only, make the smallest possible call
(one embedding or one short completion), assert only on shape (status 200, non-empty text), and
never log the key or the full response. **No gated live test has been run from this build — no
Azure subscription exists here.** When one is run, record the date, service, and result in the
changelog; do not record the key or the resource name if it identifies a private subscription.

## Upstream verification (what was actually checked)

The upstream material preserved in this repo was verified only to the
extent stated in the project changelog: file inventory (16 notebooks,
data files, `common/`/`apps/`/`infra/` trees), the legacy FastAPI
route shapes in `apps/backend/fastapi/app/server.py`, and the
`credentials.env` exclusion. **No upstream notebook was executed, no
upstream test suite was run** (the upstream repo ships no test suite
under `tests/` — the directory is empty), and no upstream benchmark is
reproduced here.

## Manual smoke checklist (after `make up`)

1. `GET /health` → `{"status":"ok","provider":"mock","database":"ok","redis":"ok"}`.
2. Register → login → create workspace → create KB.
3. Upload a small `.txt` → status becomes `indexed`.
4. Ask a question answered by that file → answer cites it.
5. `GET /api/v1/workspaces/{id}/agent-runs/trace/{trace_id}` shows the route + steps.
6. Retrieval playground returns the same chunks the chat cited.
7. Legacy `POST /invoke` with `{"user_input": "..."}` returns `{answer, trace_id, citations, agent_trace}` (unauthenticated, deprecated).
