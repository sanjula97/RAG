import hashlib

import tiktoken

from app.config import get_settings
from app.schemas import Chunk

_enc = tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(_enc.encode(text))


def _units(pages: list[tuple[int, str]], max_tokens: int) -> list[tuple[int, str]]:
    """Split pages into paragraph-sized units, keeping each unit's page number."""
    units = []
    for page_number, text in pages:
        for para in text.split("\n\n"):
            para = " ".join(para.split())  # collapse line breaks and extra spaces
            if not para:
                continue
            if count_tokens(para) <= max_tokens:
                units.append((page_number, para))
            else:
                # Oversized block: cut into token windows (rare)
                tokens = _enc.encode(para)
                for i in range(0, len(tokens), max_tokens):
                    units.append((page_number, _enc.decode(tokens[i:i + max_tokens])))
    return units


def chunk_pdf(source: str, pages: list[tuple[int, str]]) -> list[Chunk]:
    s = get_settings()
    budget = s.chunk_size - s.chunk_overlap  # new tokens per chunk (700)

    # 1) Pack units into groups of at most `budget` tokens
    groups: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    current_tokens = 0
    for page_number, text in _units(pages, budget):
        t = count_tokens(text)
        if current and current_tokens + t > budget:
            groups.append(current)
            current, current_tokens = [], 0
        current.append((page_number, text))
        current_tokens += t
    if current:
        groups.append(current)

    # 2) Merge an undersized last group into the one before it
    if len(groups) > 1:
        last_tokens = sum(count_tokens(t) for _, t in groups[-1])
        prev_tokens = sum(count_tokens(t) for _, t in groups[-2])
        if last_tokens + s.chunk_overlap < s.min_chunk_size and prev_tokens + last_tokens <= s.chunk_size:
            groups[-2].extend(groups.pop())

    # 3) Build chunks, prepending overlap from the previous chunk's body
    chunks: list[Chunk] = []
    prev_body = ""
    for index, group in enumerate(groups):
        body = "\n\n".join(text for _, text in group)
        if prev_body and s.chunk_overlap > 0:
            overlap_text = _enc.decode(_enc.encode(prev_body)[-s.chunk_overlap:])
            text = overlap_text + "\n\n" + body
        else:
            text = body
        pages_in_group = [p for p, _ in group]
        chunks.append(
            Chunk(
                chunk_id=hashlib.sha256(f"{source}:{index}".encode()).hexdigest()[:16],
                source=source,
                page_start=min(pages_in_group),
                page_end=max(pages_in_group),
                chunk_index=index,
                text=text,
                token_count=count_tokens(text),
            )
        )
        prev_body = body
    return chunks