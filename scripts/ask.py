import re
import sys

from app.generator import generate_answer
from app.retriever import retrieve


def main() -> None:
    question = " ".join(sys.argv[1:]) or "How often should a person with diabetes have an eye exam?"
    chunks = retrieve(question)
    answer = generate_answer(question, chunks)

    # Turn the model's own citation style, like 【1†L1-L5】, into plain [1]
    answer = re.sub(r"[【\[](\d+)†[^】\]]*[】\]]", r"[\1]", answer)
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}

    print(f"\nQUESTION: {question}\n")
    print("ANSWER")
    print("-" * 60)
    print(answer)

    if not cited:
        print("\nWARNING: the answer cites no sources. Treat it with caution.")
    elif max(cited) > len(chunks):
        print("\nWARNING: the answer cites a source number that doesn't exist.")

    print("\nSOURCES")
    print("-" * 60)
    for i, c in enumerate(chunks, start=1):
        mark = "cited    " if i in cited else "not cited"
        print(f"[{i}] {mark}  {c['source']} p.{c['page_start']}-{c['page_end']}  (rerank score {c['score']:.3f})")


if __name__ == "__main__":
    main()