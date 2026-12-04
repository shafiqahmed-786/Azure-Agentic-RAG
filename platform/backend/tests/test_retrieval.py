from app.services.providers import MockProvider
from app.services.retrieval import BM25, deduplicate, retrieve, rrf_fuse
from app.services.vectorstore import InMemoryVectorStore

CHUNKS = [
    {"id": "c1", "chunk_id": "c1", "document_id": "d1", "text": "Cats are small furry animals that sleep all day."},
    {"id": "c2", "chunk_id": "c2", "document_id": "d1", "text": "Dogs are loyal animals that love walks and barking."},
    {"id": "c3", "chunk_id": "c3", "document_id": "d2", "text": "The stock market price of bitcoin rose today."},
]


def _store():
    emb = MockProvider()
    vs = InMemoryVectorStore()
    vs.add_chunks([{**c, "embedding": emb.embed([c["text"]])[0]} for c in CHUNKS])
    return emb, vs


def test_bm25_ranks_relevant_first():
    scored = BM25(CHUNKS).score("cats sleep")
    assert scored[0][1]["id"] == "c1"


def test_dense_retrieval():
    emb, vs = _store()
    out = retrieve("cats sleep", CHUNKS, mode="dense", top_k=2, embedding_provider=emb, vector_store=vs)
    assert out.chunks and out.chunks[0]["chunk_id"] == "c1"


def test_hybrid_rrf():
    emb, vs = _store()
    out = retrieve("cats sleep", CHUNKS, mode="hybrid", top_k=2, embedding_provider=emb, vector_store=vs)
    assert out.mode == "hybrid" and out.chunks[0]["chunk_id"] == "c1"


def test_rrf_fusion_orders():
    fused = rrf_fuse([[{"chunk_id": "a"}, {"chunk_id": "b"}], [{"chunk_id": "b"}, {"chunk_id": "a"}]])
    assert {f["chunk_id"] for f in fused} == {"a", "b"}


def test_dedup():
    items = [{"chunk_id": "x", "text": "same"}, {"chunk_id": "x", "text": "same"}, {"chunk_id": "y", "text": "diff"}]
    assert len(deduplicate(items)) == 2


def test_threshold_filters():
    emb, vs = _store()
    out = retrieve("cats", CHUNKS, mode="bm25", top_k=5, threshold=999.0)
    assert out.chunks == []
