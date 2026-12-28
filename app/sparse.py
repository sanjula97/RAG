import re
from functools import lru_cache

from rank_bm25 import BM25Okapi

from app.vectorstore import all_payloads

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


@lru_cache
def _index():
    chunks = all_payloads()
    if not chunks:
        return None, []
    return BM25Okapi([tokenize(c["text"]) for c in chunks]), chunks


def sparse_search(query: str, top_k: int) -> list[dict]:
    bm25, chunks = _index()
    if bm25 is None:
        return []
    scores = bm25.get_scores(tokenize(query))
    ranked = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:top_k]
    return [{"score": float(scores[i]), **chunks[i]} for i in ranked if scores[i] > 0]