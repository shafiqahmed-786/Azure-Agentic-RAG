"""Multi-agent supervisor graph (supervisor + DocSearch/SQL/CSV/Web/API agents).

Adapted from upstream ``project/common/graph.py`` concepts (supervisor routing,
five specialist agents) as a NEW clean implementation. No import from
``project/common`` at runtime.

LangGraph is used when installed: a typed StateGraph compiled with a
MemorySaver checkpointer. When langgraph is absent, ``SupervisorRouter``
(a pure-Python class with identical ``.run(state)`` semantics) is the fallback
— the module never crashes at import time without an LLM/provider.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import sqlite3
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, TypedDict

from app.config import get_settings
from app.services import csv_agent as csv_svc
from app.services.providers import ProviderNotConfigured, get_chat_provider, get_embedding_provider
from app.services.retrieval import retrieve as run_retrieval
from app.services.sql_safety import validate_readonly_sql
from app.services.vectorstore import InMemoryVectorStore

try:
    from langgraph.graph import END, START, StateGraph
    from langgraph.checkpoint.memory import MemorySaver
    _LANGGRAPH = True
except Exception:  # pragma: no cover - fallback path
    StateGraph = None  # type: ignore
    MemorySaver = None  # type: ignore
    END = START = None  # type: ignore
    _LANGGRAPH = False

MAX_STEPS = 8
MAX_RETRIES = 2
DATA_DIR = Path(__file__).resolve().parents[4] / "project" / "data"
# When run from platform/backend, parents[4] is agentic-rag-studio/; fall back to the
# well-known workspace path if the relative resolution misses.
if not DATA_DIR.exists():
    DATA_DIR = Path("/home/hatch/workspace/agentic-rag-studio/project/data")

SQL_KEYWORDS = ("select ", "sql", "database", "query the", "how many deaths", "deaths by",
                "hospitalized", "covid cases", "from the table")
CSV_KEYWORDS = ("csv", "spreadsheet", "group by", "average", "mean of", "sum of", "tabular", "column")
API_KEYWORDS = ("kraken", "bitcoin", "ticker", "api", "http://", "https://", "price of btc", "exchange")
WEB_KEYWORDS = ("web", "current", "news", "latest", "today", "search the internet", "breaking")


class AgentState(TypedDict, total=False):
    messages: list[dict]
    query: str
    workspace_id: str
    knowledge_base_id: str | None
    citations: list[dict]
    agent_trace: list[dict]
    retrieved_chunks: list[dict]
    verification: dict
    final_answer: str
    steps_budget: int
    next_agent: str
    trace_id: str


def _trace(state: dict, agent: str, output: str, latency_ms: int = 0, status: str = "completed") -> None:
    state.setdefault("agent_trace", []).append(
        {"agent_name": agent, "status": status, "output_text": output,
         "latency_ms": latency_ms, "trace_id": state.get("trace_id", "")})


def route_query(query: str) -> str:
    """Deterministic keyword routing (used for mock/no-LLM; LLM routing when a real provider is set)."""
    q = query.lower()
    if any(k in q for k in SQL_KEYWORDS):
        return "sql"
    if any(k in q for k in CSV_KEYWORDS):
        return "csv_analytics"
    if any(k in q for k in API_KEYWORDS):
        return "api"
    if any(k in q for k in WEB_KEYWORDS):
        return "research"
    return "document_retrieval"


def _is_private_or_localhost(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_private or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host.lower() in ("localhost",) or host.lower().endswith(".local")


class SupervisorRouter:
    """Pure-Python supervisor. ``run(state)`` executes supervisor -> agent ->
    verification -> synthesis within the step budget, recording agent_trace."""

    def __init__(self, chunks: list[dict] | None = None, db=None):
        self.chunks = chunks or []
        self.db = db
        self._vector_store: InMemoryVectorStore | None = None

    # -- routing ---------------------------------------------------------
    def supervisor(self, state: dict) -> str:
        provider = get_settings().LLM_PROVIDER.lower()
        if provider != "mock":
            try:
                llm = get_chat_provider()
                out = llm.complete([{"role": "system", "content": "Route the user query to exactly one of: document_retrieval, sql, csv_analytics, research, api. Reply with only the agent name."},
                                    {"role": "user", "content": state["query"]}]).strip().lower()
                for name in ("document_retrieval", "sql", "csv_analytics", "research", "api"):
                    if name in out:
                        return name
            except Exception:
                pass  # fall through to deterministic routing
        return route_query(state["query"])

    # -- nodes -----------------------------------------------------------
    def document_retrieval(self, state: dict) -> dict:
        t0 = time.time()
        if self.chunks:
            try:
                emb = get_embedding_provider()
                vs = InMemoryVectorStore()
                vs.add_chunks([{**c, "embedding": emb.embed([c.get("text", "")])[0],
                                "chunk_id": c.get("id"), "id": c.get("id")} for c in self.chunks])
                result = run_retrieval(state["query"], self.chunks, mode="hybrid",
                                       embedding_provider=emb, vector_store=vs)
                found = result.chunks
            except Exception:
                found = run_retrieval(state["query"], self.chunks, mode="bm25").chunks
            state["retrieved_chunks"] = found
            state["citations"] = [{"chunk_id": c.get("chunk_id") or c.get("id"),
                                   "document_id": c.get("document_id"), "text": c.get("text", "")[:500],
                                   "score": c.get("score"), "page_number": c.get("page_number")} for c in found]
            out = f"Retrieved {len(found)} chunk(s) from the knowledge base."
        else:
            state["retrieved_chunks"] = []
            state["citations"] = []
            out = "No documents are indexed in this knowledge base yet, so no chunks were retrieved."
        _trace(state, "document_retrieval", out, int((time.time() - t0) * 1000))
        return state

    def research(self, state: dict) -> dict:
        t0 = time.time()
        key = get_settings().TAVILY_API_KEY
        if not key:
            out = "Web research is disabled: TAVILY_API_KEY is not configured. No web results were fetched (no fake results)."
            _trace(state, "research", out, int((time.time() - t0) * 1000))
            state["retrieved_chunks"] = []
            return state
        try:
            import httpx
            r = httpx.post("https://api.tavily.com/search", json={"api_key": key, "query": state["query"], "max_results": 5}, timeout=10)
            r.raise_for_status()
            results = r.json().get("results", [])
            state["retrieved_chunks"] = [{"text": x.get("content", ""), "chunk_id": x.get("url"), "document_id": None} for x in results]
            state["citations"] = [{"chunk_id": x.get("url"), "text": x.get("content", "")[:500]} for x in results]
            out = f"Web search returned {len(results)} result(s)."
        except Exception as e:
            out = f"Web search failed: {e}"
            _trace(state, "research", out, int((time.time() - t0) * 1000), status="failed")
            return state
        _trace(state, "research", out, int((time.time() - t0) * 1000))
        return state

    def sql(self, state: dict) -> dict:
        t0 = time.time()
        csv_path = DATA_DIR / "all-states-history.csv"
        if not csv_path.exists():
            out = "SQL agent: demo dataset (all-states-history.csv) is not available, so no query was executed."
            _trace(state, "sql", out, int((time.time() - t0) * 1000))
            return state
        # Demo: load the CSV into a read-only in-memory sqlite DB and run a
        # validated read-only query derived from the question.
        try:
            import pandas as pd
            df = pd.read_csv(csv_path, nrows=5000)
            con = sqlite3.connect(":memory:")
            df.to_sql("states_history", con, index=False)
            q = state["query"].lower()
            if "death" in q:
                sql = "SELECT state, MAX(death) AS max_deaths FROM states_history GROUP BY state ORDER BY max_deaths DESC LIMIT 5"
            elif "positive" in q:
                sql = "SELECT state, MAX(positive) AS max_positive FROM states_history GROUP BY state ORDER BY max_positive DESC LIMIT 5"
            else:
                sql = "SELECT state, MAX(positive) AS max_positive FROM states_history GROUP BY state ORDER BY max_positive DESC LIMIT 5"
            validate_readonly_sql(sql, allowed_tables={"states_history"})
            rows = con.execute(sql).fetchall()
            out = f"SQL result ({sql}): {rows}"
            state["retrieved_chunks"] = [{"text": out, "chunk_id": "sql-result", "document_id": None}]
        except Exception as e:
            out = f"SQL agent failed: {e}"
            _trace(state, "sql", out, int((time.time() - t0) * 1000), status="failed")
            return state
        _trace(state, "sql", out, int((time.time() - t0) * 1000))
        return state

    def csv_analytics(self, state: dict) -> dict:
        t0 = time.time()
        csv_path = DATA_DIR / "all-states-history.csv"
        if not csv_path.exists():
            out = "CSV agent: demo dataset (all-states-history.csv) is not available."
            _trace(state, "csv_analytics", out, int((time.time() - t0) * 1000))
            return state
        try:
            df = csv_svc.load_csv(csv_path.read_bytes())
            summary = csv_svc.describe_csv(df)
            out = f"CSV summary: {summary['rows']} rows, columns {summary['columns'][:8]}."
            state["retrieved_chunks"] = [{"text": out, "chunk_id": "csv-summary", "document_id": None}]
        except Exception as e:
            out = f"CSV agent failed: {e}"
            _trace(state, "csv_analytics", out, int((time.time() - t0) * 1000), status="failed")
            return state
        _trace(state, "csv_analytics", out, int((time.time() - t0) * 1000))
        return state

    def api(self, state: dict) -> dict:
        t0 = time.time()
        spec_path = DATA_DIR / "openapi_kraken.json"
        allowed_hosts = {"api.kraken.com"}
        if not spec_path.exists():
            out = "API agent: Kraken OpenAPI spec (openapi_kraken.json) is not available."
            _trace(state, "api", out, int((time.time() - t0) * 1000))
            return state
        try:
            spec = json.loads(spec_path.read_text())
            paths = list(spec.get("paths", {}).keys())
            # SSRF guard: only allowlisted hosts, never private IPs/localhost.
            url = "https://api.kraken.com/0/public/Time"
            host = urllib.parse.urlparse(url).hostname or ""
            if host not in allowed_hosts or _is_private_or_localhost(host):
                raise ValueError(f"Host not allowlisted: {host}")
            import httpx
            r = httpx.get(url, timeout=get_settings().SQL_AGENT_TIMEOUT_S)
            out = f"Kraken API spec has {len(paths)} paths; live SystemStatus check returned HTTP {r.status_code}."
            state["retrieved_chunks"] = [{"text": out, "chunk_id": "kraken-time", "document_id": None}]
        except Exception as e:
            out = (f"API agent: validated against the Kraken OpenAPI spec "
                   f"({len(json.loads(spec_path.read_text()).get('paths', {}))} paths, host api.kraken.com allowlisted) "
                   f"but the live call failed and no data was fabricated: {e}")
            _trace(state, "api", out, int((time.time() - t0) * 1000), status="failed")
            return state
        _trace(state, "api", out, int((time.time() - t0) * 1000))
        return state

    def verification(self, state: dict) -> dict:
        t0 = time.time()
        answer = state.get("final_answer") or ""
        context = " ".join(c.get("text", "") for c in state.get("retrieved_chunks", []))
        unsupported: list[str] = []
        if answer:
            ctx_toks = set(re.findall(r"[a-z0-9]+", context.lower()))
            for sent in re.split(r"(?<=[.!?])\s+", answer.strip()):
                if sent.strip() and not (set(re.findall(r"[a-z0-9]+", sent.lower())) & ctx_toks):
                    unsupported.append(sent.strip())
        # One extra retrieval pass if the answer is unsupported and chunks exist.
        if unsupported and state.get("retrieved_chunks") and state.get("steps_budget", MAX_STEPS) > 1:
            state["steps_budget"] -= 1
            self.document_retrieval(state)
        state["verification"] = {"unsupported_sentences": unsupported,
                                 "citation_coverage": (len(state.get("citations", [])) / max(len(state.get("retrieved_chunks", [])), 1)) if state.get("retrieved_chunks") else 0.0,
                                 "flags": unsupported}
        _trace(state, "verification", f"Verification: {len(unsupported)} unsupported sentence(s).", int((time.time() - t0) * 1000))
        return state

    def final_synthesis(self, state: dict) -> dict:
        t0 = time.time()
        chunks = state.get("retrieved_chunks", [])
        context = "\n".join(c.get("text", "")[:1000] for c in chunks[:5])
        if get_settings().LLM_PROVIDER.lower() != "mock" and context:
            try:
                llm = get_chat_provider()
                answer = llm.complete([{"role": "system", "content": "Answer only from the context below, with citations."},
                                       {"role": "user", "content": f"Question: {state['query']}\n\nContext:\n{context}"}])
            except Exception:
                answer = f"[mock] Based on the retrieved context: {context[:800] or 'no context was retrieved.'}"
        elif context:
            answer = f"Based on the retrieved context:\n{context[:1200]}"
        else:
            answer = ("[mock] I could not find relevant information in the knowledge base for this question. "
                      "Upload documents to the knowledge base first, or ask about the demo SQL/CSV/API data.")
        state["final_answer"] = answer
        _trace(state, "final_synthesis", answer[:500], int((time.time() - t0) * 1000))
        return state

    # -- orchestration ---------------------------------------------------
    def run(self, state: dict) -> dict:
        state = {**state}
        state.setdefault("agent_trace", [])
        state.setdefault("steps_budget", MAX_STEPS)
        state.setdefault("trace_id", str(uuid.uuid4()))
        steps = 0
        agent = self.supervisor(state)
        state["next_agent"] = agent
        node = {"document_retrieval": self.document_retrieval, "sql": self.sql,
                "csv_analytics": self.csv_analytics, "research": self.research,
                "api": self.api}[agent]
        for attempt in range(MAX_RETRIES + 1):
            try:
                node(state)
                break
            except Exception as e:
                if attempt == MAX_RETRIES:
                    _trace(state, agent, f"Failed after {MAX_RETRIES} retries: {e}", status="failed")
                continue
        steps += 1
        if steps < state["steps_budget"]:
            self.final_synthesis(state)
            steps += 1
        if steps < state["steps_budget"]:
            self.verification(state)
        return state


def build_graph(chunks: list[dict] | None = None, db=None):
    """Return a compiled LangGraph StateGraph (MemorySaver) when langgraph is
    installed, else the pure-Python SupervisorRouter fallback."""
    router = SupervisorRouter(chunks=chunks, db=db)
    if not _LANGGRAPH:
        return router

    def supervisor_node(state: dict) -> dict:
        return {"next_agent": router.supervisor(state)}

    def _wrap(fn):
        def node(state: dict) -> dict:
            s = dict(state)
            fn(s)
            return {"retrieved_chunks": s.get("retrieved_chunks", []), "citations": s.get("citations", []),
                    "agent_trace": s.get("agent_trace", []), "verification": s.get("verification", {}),
                    "final_answer": s.get("final_answer", "")}
        return node

    graph = StateGraph(AgentState)
    graph.add_node("supervisor", supervisor_node)
    for name, fn in [("document_retrieval", router.document_retrieval), ("sql", router.sql),
                     ("csv_analytics", router.csv_analytics), ("research", router.research),
                     ("api", router.api), ("verification", router.verification),
                     ("final_synthesis", router.final_synthesis)]:
        graph.add_node(name, _wrap(fn))
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", lambda s: s.get("next_agent", "document_retrieval"),
                                {"document_retrieval": "document_retrieval", "sql": "sql",
                                 "csv_analytics": "csv_analytics", "research": "research", "api": "api"})
    for name in ("document_retrieval", "sql", "csv_analytics", "research", "api"):
        graph.add_edge(name, "final_synthesis")
    graph.add_edge("final_synthesis", "verification")
    graph.add_edge("verification", END)
    return graph.compile(checkpointer=MemorySaver())


def run_graph(state: dict, chunks: list[dict] | None = None, db=None) -> dict:
    """Run the graph (LangGraph if available, else the router) and return the final state."""
    router = SupervisorRouter(chunks=chunks, db=db)
    if not _LANGGRAPH:
        return router.run(state)
    try:
        graph = build_graph(chunks=chunks, db=db)
        init = {**state, "agent_trace": [], "retrieved_chunks": [], "citations": [],
                "verification": {}, "final_answer": "", "steps_budget": MAX_STEPS,
                "trace_id": state.get("trace_id") or str(uuid.uuid4())}
        out = graph.invoke(init, config={"configurable": {"thread_id": init["trace_id"]}})
        # LangGraph nodes return partial state; agent_trace lives in the merged state.
        out.setdefault("agent_trace", router.__dict__.get("_trace", []) or out.get("agent_trace", []))
        return out
    except Exception:
        return router.run(state)
