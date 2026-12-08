from pathlib import Path

from app.embedder import embed_texts
from app.schemas import Chunk
from app.vectorstore import count, reset_collection, upsert_chunks


def main() -> None:
    path = Path("data/chunks.jsonl")
    if not path.exists():
        print("data/chunks.jsonl not found. Run: python -m scripts.chunk_pdfs")
        return

    lines = path.read_text(encoding="utf-8").splitlines()
    chunks = [Chunk.model_validate_json(line) for line in lines if line.strip()]
    print(f"Loaded {len(chunks)} chunks")

    vectors = embed_texts([c.text for c in chunks])
    print(f"Created {len(vectors)} vectors, each with {len(vectors[0])} numbers")

    reset_collection(len(vectors[0]))
    upsert_chunks(chunks, vectors)
    print(f"Stored. The collection now holds {count()} points.")


if __name__ == "__main__":
    main()