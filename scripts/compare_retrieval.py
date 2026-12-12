import sys

from app.hybrid import dense_results, hybrid_search
from app.sparse import sparse_search


def show(title: str, results: list[dict]) -> None:
    print(f"\n=== {title} ===")
    for i, c in enumerate(results, start=1):
        extra = ""
        if "dense_rank" in c:
            extra = f"  (dense #{c['dense_rank']}, keyword #{c['sparse_rank']})"
        snippet = c["text"][:90].replace("\n", " ")
        print(f"[{i}] {c['source']} p.{c['page_start']}-{c['page_end']}{extra}\n     {snippet}...")


def main() -> None:
    query = " ".join(sys.argv[1:]) or "How often should a person with diabetes have an eye exam?"
    print(f"Query: {query}")
    show("DENSE ONLY", dense_results(query, 5))
    show("KEYWORD (BM25) ONLY", sparse_search(query, 5))
    show("HYBRID", hybrid_search(query, 5))


if __name__ == "__main__":
    main()