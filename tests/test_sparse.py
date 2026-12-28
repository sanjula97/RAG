import app.sparse as sparse

PAYLOADS = [
    {"chunk_id": "a", "text": "moderate NPDR follow-up every 6 months after referral"},
    {"chunk_id": "b", "text": "fundus camera cost is higher than an ophthalmoscope"},
    {"chunk_id": "c", "text": "training for nurses and optometrists in primary care"},
    {"chunk_id": "d", "text": "referral forms and registers for defaulters"},
]


def test_index_is_built_from_the_vector_store(monkeypatch):
    monkeypatch.setattr(sparse, "all_payloads", lambda: PAYLOADS)
    sparse._index.cache_clear()
    results = sparse.sparse_search("NPDR follow-up", top_k=1)
    assert results[0]["chunk_id"] == "a"
    sparse._index.cache_clear()


def test_empty_store_returns_no_results(monkeypatch):
    monkeypatch.setattr(sparse, "all_payloads", lambda: [])
    sparse._index.cache_clear()
    assert sparse.sparse_search("anything", top_k=3) == []
    sparse._index.cache_clear()