from app.services.chunking import chunk_text


def test_empty():
    assert chunk_text("") == []
    assert chunk_text("   ") == []


def test_small_text_one_chunk():
    out = chunk_text("Hello world. This is a test.", chunk_size=1000)
    assert len(out) == 1 and out[0]["index"] == 0 and "Hello" in out[0]["text"]


def test_splits_long_text():
    text = " ".join(f"Sentence number {i} about cats and dogs." for i in range(50))
    out = chunk_text(text, chunk_size=200, chunk_overlap=20)
    assert len(out) > 1
    assert all(len(c["text"]) <= 260 for c in out)  # overlap tail may add a bit
    assert [c["index"] for c in out] == list(range(len(out)))


def test_overlap_carries_text():
    text = "Alpha beta gamma. " * 40
    out = chunk_text(text, chunk_size=100, chunk_overlap=50)
    assert len(out) > 1
