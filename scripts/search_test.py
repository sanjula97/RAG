import sys

from app.embedder import embed_query
from app.vectorstore import search


def main() -> None:
    query = " ".join(sys.argv[1:]) or "Who should be screened for diabetic retinopathy?"
    print(f"Query: {query}")
    for rank, hit in enumerate(search(embed_query(query), top_k=5), start=1):
        p = hit.payload
        print(f"\n[{rank}] score={hit.score:.3f}  {p['source']} p.{p['page_start']}-{p['page_end']}")
        print(p["text"][:300].replace("\n", " ") + "...")


if __name__ == "__main__":
    main()