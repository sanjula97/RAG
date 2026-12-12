from app.config import get_settings
from app.hybrid import dense_results, hybrid_search


def retrieve(question: str, top_k: int | None = None, mode: str = "hybrid") -> list[dict]:
    k = top_k or get_settings().top_k
    if mode == "dense":
        return dense_results(question, k)
    return hybrid_search(question, k)