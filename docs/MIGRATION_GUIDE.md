# Migration Guide — Upstream Accelerator → Enterprise Edition

Upstream: `pablomarin/RAG-Agents-Accelerator` (MIT, Copyright (c) Microsoft
Corporation), a 3–5 day workshop POC. This edition rebuilds it as a
deployable product while preserving the original material. The upstream
README is preserved verbatim at [`ORIGINAL_README.md`](ORIGINAL_README.md).

## Preserved as-is (do not edit to fix platform behaviour)

| What | Where | Notes |
| --- | --- | --- |
| Shared agent code | `common/` (`graph.py`, `prompts.py`, `utils.py`, `cosmosdb_checkpointer.py`, `audio_utils.py`, `requirements.txt`) | LangChain/LangGraph supervisor, CosmosDB checkpointer, prompts |
| Legacy backends | `apps/backend/fastapi/`, `apps/backend/botservice/` | FastAPI `/invoke`/`/batch`/`/stream` + Bot Framework `/api/messages` |
| Legacy frontend | `apps/frontend/` | Streamlit app (`Home.py`, pages `1_Search.py`, `2_BotService_Chat.py`, `3_FastAPI_Chat.py`) |
| Azure infra | `infra/` (Bicep), `azuredeploy.bicep`, `azuredeploy.json`, `azure.yaml` | Provisions the *original* Azure architecture; not updated for this edition — see [`DEPLOYMENT.md`](DEPLOYMENT.md#azure-deployment-preserved-upstream-path) |
| Notebooks | `notebooks/` — 16 files, 15 lessons (01 Load Data → 15 FastAPI) | Learning material; still reference Azure + `credentials.env` |
| Data | `data/` (`all-states-history.csv`, `openapi_kraken.json`, `books.zip` 54 MB, `cord19mini.zip` 43 MB, `friends_transcripts.zip`) | Demo datasets |
| Images, slides | `images/`, `*.pptx`, `*.vsdx` | Workshop assets |
| Docs | `docs/CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `SUPPORT.md`, `Latest_Release_Notes.md` | Upstream community docs |
| License | `LICENSE.txt` | MIT, Microsoft Corporation — unchanged |

## Excluded (and why)

| What | Why |
| --- | --- |
| `credentials.env` (2,313 bytes, live Azure keys) | **Security.** Excluded, values never reproduced. Rotate every key it held. See [`SECURITY.md`](SECURITY.md#the-credentialsenv-exclusion) |
| `temp_audio_play.wav` (370 KB) | Generated audio artefact, not source |
| `apps/backend/botservice/backend.zip`, `apps/backend/fastapi/backend.zip`, `apps/frontend/frontend.zip` | Stale generated deployment bundles |
| `data/all-states-history.csv.1` | Duplicate of `all-states-history.csv` |

## Replaced

| Upstream | This edition | Notes |
| --- | --- | --- |
| Streamlit frontend (`apps/frontend/`) | Next.js frontend (`platform/frontend/`) | Same user journeys (search, chat, bot chat) rebuilt as a product UI with auth, workspaces, trace panel, playground, evaluations, analytics |
| Legacy FastAPI only (`/invoke`, `/batch`, `/stream`, no auth, CORS `*`) | Versioned `/api/v1` API + deprecated legacy shims | Auth (JWT), RBAC, validation, CORS allow-list. Legacy routes kept as shims — see [`API_REFERENCE.md`](API_REFERENCE.md#legacy-endpoints-deprecated) |
| Azure AI Search as the only vector store | PostgreSQL + pgvector (default); Azure AI Search optional | One required database; chunks + app data in one transaction |
| CosmosDB checkpointer as the only conversation store | PostgreSQL (`conversations`/`messages`); CosmosDB checkpointer optional | Upstream checkpointer code preserved, not the default |
| Azure SQL for the SQL agent demo | SQL agent kept read-only; default demo data path is the CSV/SQLite-compatible seed (planned) | The agent's read-only contract is unchanged in spirit, enforced in code |
| `credentials.env` + `load_dotenv` | `.env` (git-ignored) + `.env.example` (placeholders) | No live keys in the repo, ever |
| No auth, no multi-tenancy | JWT + bcrypt, workspaces, owner/admin/member/viewer RBAC | Breaking change for anyone who used the upstream API directly — that API had no auth to preserve |

## Behaviour changes to expect

- **Chat responses differ in shape.** Legacy `/invoke` returns
  `{ final_answer }`; v1 chat returns answer + citations + route +
  run id, and streams structured SSE events. The legacy shim maps
  between them, but clients parsing raw upstream SSE text chunks will
  see the v1 event envelope instead.
- **Thread ids → conversation ids.** Legacy `thread_id` is mapped to a
  v1 `conversation_id` (UUID). Old thread ids are not portable across
  the migration — start new conversations.
- **Retrieval quality will differ.** pgvector + heuristic reranker is
  not Azure AI Search + (upstream) semantic ranker. Measure with the
  evaluations harness before claiming parity — no parity number is
  claimed here.
- **Mock provider answers are not Azure OpenAI answers.** With no key
  configured, answers are deterministic mock text. Set a real provider
  for production quality.
- **Notebooks are not migrated.** They still target the upstream Azure
  setup. Do not expect them to run against `platform/`.

## Migration steps (for an upstream user)

1. Copy your documents (not `credentials.env`) into a new knowledge
   base via the UI or `POST /api/v1/documents`.
2. Re-create any CosmosDB-backed conversation history you need — there
   is no automated importer from CosmosDB checkpointer state.
3. Point clients at `/api/v1/chat`; keep `/invoke` only as a stopgap.
4. Re-run your evaluation questions as a gold set in
   `/api/v1/evaluations` and record the baseline before tuning.
5. Rotate any keys that were in your copy of `credentials.env`.
