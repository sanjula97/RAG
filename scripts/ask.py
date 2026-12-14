import sys

from app.answering import answer_question
from app.retriever import retrieve

from app.prompts import active_version

STATUS_LABELS = {
    "verified": "passed",
    "verified_after_retry": "passed after one retry",
    "failed": "FAILED - answer withheld",
}


def main() -> None:
    question = " ".join(sys.argv[1:]) or "How often should a person with diabetes have an eye exam?"
    chunks = retrieve(question)
    result = answer_question(question, chunks)
    report = result.report

    print(f"\nQUESTION: {question}\n")
    print(f"Prompt version: {active_version()}")
    print("ANSWER")
    print("-" * 60)
    print(result.text)

    print(f"\nCITATION CHECK: {STATUS_LABELS[result.status]} (attempts: {result.attempts})")
    if result.status == "failed":
        for problem in report.hard_problems:
            print(f"  problem: the answer {problem}")
    for block in report.uncited_blocks:
        print(f"  note: no citation on: {block}")

    print("\nSOURCES")
    print("-" * 60)
    for i, c in enumerate(chunks, start=1):
        mark = "cited    " if i in report.cited and result.status != "failed" else "not cited"
        print(f"[{i}] {mark}  {c['source']} p.{c['page_start']}-{c['page_end']}  (rerank score {c['score']:.3f})")
        if result.status == "failed":
            print("     " + c["text"][:200].replace("\n", " ") + "...")


if __name__ == "__main__":
    main()