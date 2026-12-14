from pathlib import Path

from app.chunker import chunk_pdf
from app.loader import load_pdf_directory

SKIP_FIRST_PAGES = {"RAG1.pdf": 8, "RAG2.pdf": 0}  # set RAG2 after checking its front matter


def main() -> None:
    docs = load_pdf_directory("data/pdfs")
    if not docs:
        print("No PDFs with text found in data/pdfs/")
        return

    all_chunks = []
    for name, pages in docs.items():
        pages = [(n, t) for n, t in pages if n > SKIP_FIRST_PAGES.get(name, 0)]
        chunks = chunk_pdf(name, pages)
        chunks = [c for c in chunks if c.token_count >= 100]  # drop cover/blank-page fragments
        chunks = [c for c in chunks if c.text.count("http") < 4]  # drop reference lists
        print(f"{name}: {len(pages)} pages -> {len(chunks)} chunks")
        all_chunks.extend(chunks)

    counts = [c.token_count for c in all_chunks]
    print(f"\nTotal chunks: {len(all_chunks)}")
    print(f"Tokens per chunk: min={min(counts)}, max={max(counts)}, avg={sum(counts) // len(counts)}")
    print(f"Chunks under 500 tokens: {sum(1 for n in counts if n < 500)}")

    out = Path("data/chunks.jsonl")
    with out.open("w", encoding="utf-8") as f:
        for c in all_chunks:
            f.write(c.model_dump_json() + "\n")
    print(f"\nSaved to {out}")

    for c in all_chunks[:3]:
        print(f"\n--- {c.source} p.{c.page_start}-{c.page_end} ({c.token_count} tokens) ---")
        print(c.text[:400] + "...")


if __name__ == "__main__":
    main()