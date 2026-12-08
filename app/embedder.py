from functools import lru_cache

from sentence_transformers import SentenceTransformer

from app.config import get_settings

# bge models work best when search queries start with this instruction
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache
def _model() -> SentenceTransformer:
    # Downloads the model on first use, then reuses the local copy
    return SentenceTransformer(get_settings().embedding_model)


def embed_texts(texts: list[str]) -> list[list[float]]:
    vectors = _model().encode(
        texts, batch_size=32, normalize_embeddings=True, show_progress_bar=True
    )
    return vectors.tolist()


def embed_query(text: str) -> list[float]:
    vector = _model().encode(QUERY_PREFIX + text, normalize_embeddings=True)
    return vector.tolist()