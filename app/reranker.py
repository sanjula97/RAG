from functools import lru_cache

from sentence_transformers import CrossEncoder

from app.config import get_settings

WINDOW_WORDS = 300  # about 400 tokens, which fits the model's 512-token limit
STRIDE_WORDS = 250


@lru_cache
def _model() -> CrossEncoder:
    # Downloads the model (about 90 MB) on first use
    return CrossEncoder(get_settings().rerank_model, max_length=512)


def _windows(text: str) -> list[str]:
    words = text.split()
    if len(words) <= WINDOW_WORDS:
        return [text]
    starts = range(0, len(words) - WINDOW_WORDS + STRIDE_WORDS, STRIDE_WORDS)
    return [" ".join(words[s:s + WINDOW_WORDS]) for s in starts]


def rerank(query: str, chunks: list[dict], top_k: int) -> list[dict]:
    if not chunks:
        return []

    pairs, owners = [], []
    for index, chunk in enumerate(chunks):
        for window in _windows(chunk["text"]):
            pairs.append((query, window))
            owners.append(index)

    scores = _model().predict(pairs, batch_size=16, show_progress_bar=False)

    best = [float("-inf")] * len(chunks)
    for index, score in zip(owners, scores):
        best[index] = max(best[index], float(score))

    ranked = [
        {**chunk, "fusion_score": chunk["score"], "score": score}
        for chunk, score in zip(chunks, best)
    ]
    ranked.sort(key=lambda c: c["score"], reverse=True)
    return ranked[:top_k]