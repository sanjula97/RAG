import json
import re
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

CHUNKS_PATH = Path("data/chunks.jsonl")
_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


@lru_cache
def _index():
    lines = CHUNKS_PATH.read_text(encoding="utf-8").splitlines()
    chunks = [json.loads(line) for line in lines if line.strip()]
    return BM25Okapi([tokenize(c["text"]) for c in chunks]), chunks


def sparse_search(query: str, top_k: int) -> list[dict]:
    bm25, chunks = _index()
    scores = bm25.get_scores(tokenize(query))
    ranked = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:top_k]
    return [{"score": float(scores[i]), **chunks[i]} for i in ranked if scores[i] > 0]