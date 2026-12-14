from app.config import get_settings
from app.embedder import embed_query
from app.sparse import sparse_search
from app.vectorstore import search as dense_search

RRF_K = 60  # standard constant; higher values flatten the effect of rank


def dense_results(query: str, top_k: int) -> list[dict]:
    hits = dense_search(embed_query(query), top_k)
    return [{"score": hit.score, **hit.payload} for hit in hits]


def hybrid_search(query: str, top_k: int | None = None, candidates: int = 20) -> list[dict]:
    k = top_k or get_settings().top_k
    fused: dict[str, dict] = {}

    for name, results in (
        ("dense", dense_results(query, candidates)),
        ("sparse", sparse_search(query, candidates)),
    ):
        for rank, chunk in enumerate(results, start=1):
            entry = fused.setdefault(
                chunk["chunk_id"],
                {**chunk, "score": 0.0, "dense_rank": None, "sparse_rank": None},
            )
            entry["score"] += 1.0 / (RRF_K + rank)
            entry[f"{name}_rank"] = rank

    return sorted(fused.values(), key=lambda c: c["score"], reverse=True)[:k]