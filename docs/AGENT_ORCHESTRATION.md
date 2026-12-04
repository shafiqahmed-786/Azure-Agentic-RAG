# Agent Orchestration

> Status: implemented in `platform/backend/app/agents/graph.py`
> (LangGraph `StateGraph` with `MemorySaver`, deterministic fallback
> router when LangGraph/LLM is unavailable). The upstream supervisor
> implementation is preserved and readable at `common/graph.py`. Nothing
> in this document claims a measured routing accuracy — none has been run.

## Overview

One supervisor decides **which specialist can answer**; specialists do
the work; the supervisor assembles the grounded answer. This is the
upstream LangGraph supervisor pattern (`common/graph.py`,
`langgraph-supervisor`), re-implemented in the new backend with explicit
tracing so every routing decision is inspectable after the fact.

```mermaid
flowchart TB
    Q([User query]) --> SUP[Supervisor<br/>classify + route]
    SUP -->|docs / general| DOC[DocSearch agent<br/>pgvector retrieval]
    SUP -->|tabular stats| SQL[SQL agent<br/>read-only, see SECURITY.md]
    SUP -->|CSV question| CSV[CSV agent<br/>pandas over uploaded CSV]
    SUP -->|current events / web| WEB[Web agent<br/>Tavily — needs key]
    SUP -->|external API| API[API agent<br/>OpenAPI-described service]
    SUP -->|low confidence / agent error| FB[DocSearch fallback]
    DOC --> ANS[Answer assembly<br/>+ citations]
    SQL --> ANS
    CSV --> ANS
    WEB --> ANS
    API --> ANS
    FB --> ANS
    ANS --> OUT([SSE stream to user])
```

## The supervisor

**Input:** the user message, the active workspace/knowledge-base context,
conversation history (last N turns, from PostgreSQL), and which agents are
currently enabled (Web is disabled without `TAVILY_API_KEY`; SQL/CSV are
disabled when no tabular source is attached).

**Routing (intended):** a small classification step — an LLM call with a
short routing prompt when a real provider is configured, or a
keyword/heuristic classifier under the mock provider — picks one agent
and records a confidence score. The route, confidence and the reasoning
summary are written to the agent-run trace
(`GET /api/v1/agent-runs/{id}`).

**Fallback rule:** if confidence is below threshold, or the chosen agent
raises an error, the supervisor routes to DocSearch over the active
knowledge base and marks the run `fallback: true`. A fallback is never
silent: the trace and the analytics event both record it.

**Multi-agent (not implemented):** fan-out to two agents (e.g. DocSearch
+ SQL) is not implemented in this edition — there is no `fan_out` request
field. Single-agent routing is the behaviour; the verification agent may
request one extra retrieval pass.

## Specialist agents

| Agent | Source | What it does | Disabled when |
| --- | --- | --- | --- |
| DocSearch | Knowledge-base chunks in pgvector | Retrieve top-k, rerank (heuristic), return chunks + scores | No knowledge base selected |
| SQL | Attached database (upstream demo: COVID US-state stats, `data/all-states-history.csv` loaded to SQL) | NL → SQL, validate read-only, execute, tabulate result | No SQL source attached |
| CSV | Uploaded CSV in the knowledge base | Load with pandas, answer aggregations / lookups, cite row ranges | No CSV in the KB |
| Web | Tavily search | Search the live web, fetch top pages (SSRF-guarded), summarise with citations | `TAVILY_API_KEY` empty |
| API | OpenAPI-described service (upstream demo: Kraken, `data/openapi_kraken.json`) | Pick an operation, call it, format the result | No API spec attached |

Each agent returns a uniform result envelope (planned):

```json
{
  "agent": "docsearch",
  "answer": "...",
  "citations": [{"chunk_id": "uuid", "document_name": "paper.pdf",
                 "page_number": 3, "score": 0.81, "snippet": "..."}],
  "usage": {"prompt_tokens": 0, "completion_tokens": 0},
  "latency_ms": 412,
  "fallback": false
}
```

Under the mock provider, `usage` token counts are `0` — the mock does
not call a real model and must not invent token usage.

## Conversation memory

- Short-term memory: the last N turns of the active conversation,
  loaded from PostgreSQL and included in the prompt (planned default
  N = 10, configurable per workspace).
- Long-term memory: upstream used a CosmosDB checkpointer
  (`common/cosmosdb_checkpointer.py`, preserved). In this edition the
  checkpointer is optional; conversation persistence is PostgreSQL
  (`conversations` + `messages` tables). The LangGraph checkpointer
  path is **not** the default — see
  [`MIGRATION_GUIDE.md`](MIGRATION_GUIDE.md).
- Thread ids: the legacy API used `thread_id` (see
  [`API_REFERENCE.md`](API_REFERENCE.md#legacy-endpoints-deprecated));
  the new API uses `conversation_id` (UUID). The legacy shim maps
  `thread_id` → conversation.

## Tracing & observability

Every chat turn creates an **agent run** (`agent_runs` table) with:

- `id`, `conversation_id`, `user_id`, `workspace_id`
- `route`: agent chosen, `confidence`, `fallback` flag
- `steps`: ordered list of `{agent, started_at, ended_at, latency_ms,
  status, detail}` — one step per agent invoked
- `citations`: chunk ids used in the final answer
- `usage`: token counts (0 under mock)
- `status`: `running | completed | failed`, `error` if failed

The frontend renders this as an agent-trace panel; the API exposes runs at
`GET /api/v1/workspaces/{id}/agent-runs` and per-trace at
`GET /api/v1/workspaces/{id}/agent-runs/trace/{trace_id}`. Analytics
aggregates counts per workspace at
`GET /api/v1/workspaces/{id}/analytics/overview`; there is no
`/analytics/routing` endpoint in this edition.

## SSE streaming events

During a chat stream the backend emits, in order (see
[`API_REFERENCE.md`](API_REFERENCE.md#chat)):

1. `agent_start` — `{agent_name, trace_id}` when an agent begins
2. `token` — `{token}` (or `{text}`) deltas of the answer (repeated)
3. `citation` — a full Citation object `{chunk_id, document_name,
   page_number, score, snippet}` per cited chunk
4. `agent_end` — `{agent_name, latency_ms}` when an agent finishes
5. `done` — `{trace_id, answer, citations, agent_runs}` on success, or
   `error` — `{detail}` on failure

## Upstream mapping

| Upstream (`common/graph.py`, notebooks 12, 15) | This edition |
| --- | --- |
| LangGraph supervisor + `build_async_workflow()` | Supervisor service in `app/agents/` (planned), same agent set |
| CosmosDB checkpointer | Optional; PostgreSQL is the default |
| `AskRequest{user_input, thread_id}` | `POST /api/v1/chat` with `conversation_id`; legacy `/invoke` shim preserved |
| Streamlit chat pages | Next.js chat page with trace panel |
| Notebook 12 (Smart Agent) | Preserved as learning material; behaviour spec for the supervisor |

## Known limits

- Routing accuracy has **not been measured** on this build; no accuracy
  number is claimed. The evaluation harness
  ([`TESTING.md`](TESTING.md)) is the intended way to measure it.
- The mock provider's heuristic router is keyword-based and will
  misroute paraphrased queries more often than an LLM router would.
- Fan-out (multi-agent merge) is planned, not the default path.
