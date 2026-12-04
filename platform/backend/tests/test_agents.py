from app.agents.graph import SupervisorRouter, build_graph, route_query, run_graph

CHUNKS = [{"id": "c1", "chunk_id": "c1", "document_id": "d1",
           "text": "Cats are small furry animals that sleep all day."}]


def test_routing_keywords():
    assert route_query("SELECT state FROM states_history") == "sql"
    assert route_query("how many deaths by state") == "sql"
    assert route_query("summarise this csv file") == "csv_analytics"
    assert route_query("what is the latest bitcoin price on kraken api") == "api"
    assert route_query("latest news today") == "research"
    assert route_query("what do cats eat") == "document_retrieval"


def test_mock_doc_run():
    out = SupervisorRouter(chunks=CHUNKS).run({"query": "what do cats eat", "workspace_id": "w1"})
    assert out["final_answer"]
    assert out["agent_trace"]
    assert out["steps_budget"] <= 8
    assert any(t["agent_name"] == "document_retrieval" for t in out["agent_trace"])


def test_mock_sql_run():
    out = SupervisorRouter().run({"query": "SELECT state, MAX(death) FROM states_history", "workspace_id": "w1"})
    assert any(t["agent_name"] == "sql" for t in out["agent_trace"])


def test_mock_csv_run():
    out = SupervisorRouter().run({"query": "describe this csv file", "workspace_id": "w1"})
    assert any(t["agent_name"] == "csv_analytics" for t in out["agent_trace"])


def test_verification_flags_uncited():
    r = SupervisorRouter(chunks=CHUNKS)
    state = {"query": "cats", "workspace_id": "w1", "final_answer": "Zebras live on Mars and eat rocks.",
             "retrieved_chunks": CHUNKS, "citations": [], "agent_trace": [], "steps_budget": 8}
    r.verification(state)
    assert state["verification"]["unsupported_sentences"]


def test_build_graph_returns_something():
    g = build_graph(chunks=CHUNKS)
    assert g is not None
    out = run_graph({"query": "what do cats eat", "workspace_id": "w1"}, chunks=CHUNKS)
    assert out.get("final_answer")
