from app.config import get_settings
from app.embedder import embed_query
from app.vectorstore import search


def retrieve(question: str, top_k: int | None = None) -> list[dict]:
    k = top_k or get_settings().top_k
    hits = search(embed_query(question), k)
    return [{"score": hit.score, **hit.payload} for hit in hits]