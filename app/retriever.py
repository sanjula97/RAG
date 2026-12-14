from app.config import get_settings
from app.hybrid import dense_results, hybrid_search
from app.reranker import rerank


def retrieve(question: str, top_k: int | None = None, mode: str = "rerank") -> list[dict]:
    s = get_settings()
    k = top_k or s.top_k
    if mode == "dense":
        return dense_results(question, k)
    if mode == "hybrid":
        return hybrid_search(question, k)
    candidates = hybrid_search(question, s.rerank_candidates)
    return rerank(question, candidates, k)