import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from app.answering import answer_question
from app.prompts import active_version
from app.retriever import retrieve

QUESTIONS_PATH = Path("eval/questions.json")
RESULTS_DIR = Path("eval/results")
MODES = ["dense", "hybrid", "rerank"]
TOP_K = 5


def norm(text: str) -> str:
    """Lowercase, and make dashes and thousands separators comparable."""
    return text.lower().replace("–", "-").replace("—", "-").replace(",", "")


def is_match(chunk: dict, expected: list[dict]) -> bool:
    pages = set(range(chunk["page_start"], chunk["page_end"] + 1))
    return any(
        chunk["source"] == e["source"] and pages & set(e["pages"]) for e in expected
    )


def label(chunk: dict) -> str:
    return f"{chunk['source']} p.{chunk['page_start']}-{chunk['page_end']}"


def evaluate_retrieval(questions: list[dict]) -> dict:
    answerable = [q for q in questions if q.get("answerable", True)]
    summary = {}
    for mode in MODES:
        hit1 = hit5 = 0
        reciprocal = []
        misses = []
        for q in answerable:
            chunks = retrieve(q["question"], TOP_K, mode=mode)
            rank = next(
                (i for i, c in enumerate(chunks, start=1) if is_match(c, q["expected"])),
                None,
            )
            if rank is not None:
                hit5 += 1
                hit1 += 1 if rank == 1 else 0
            else:
                misses.append(
                    {"id": q["id"], "question": q["question"], "retrieved": [label(c) for c in chunks]}
                )
            reciprocal.append(1 / rank if rank else 0.0)
        n = len(answerable)
        summary[mode] = {
            "hit_at_1": hit1 / n,
            "hit_at_5": hit5 / n,
            "mrr": sum(reciprocal) / n,
            "misses": misses,
        }
    return summary


def evaluate_answers(questions: list[dict], pause: float) -> list[dict]:
    rows = []
    for q in questions:
        try:
            chunks = retrieve(q["question"], TOP_K)  # the full pipeline: hybrid + rerank
            result = answer_question(q["question"], chunks)
        except RuntimeError as error:
            print(f"  {q['id']}: error - {error}")
            rows.append({"id": q["id"], "status": "error", "attempts": 0, "answer": "", "error": str(error)})
            time.sleep(pause)
            continue

        row = {
            "id": q["id"],
            "status": result.status,
            "attempts": result.attempts,
            "answer": result.text,
        }
        if q.get("answerable", True):
            facts = q.get("key_facts", [])
            row["facts_total"] = len(facts)
            row["facts_found"] = sum(norm(f) in norm(result.text) for f in facts)
        else:
            row["refused"] = result.report.is_refusal
        rows.append(row)
        print(f"  {q['id']}: {result.status}")
        time.sleep(pause)
    return rows


def summarize_answers(all_rows: list[dict]) -> dict:
    rows = [r for r in all_rows if r["status"] != "error"]
    summary = {"errors": len(all_rows) - len(rows)}
    if not rows:
        return summary
    n = len(rows)
    fact_rows = [r for r in rows if r.get("facts_total")]
    refusal_rows = [r for r in rows if "refused" in r]
    facts_total = sum(r["facts_total"] for r in fact_rows)
    summary.update(
        {
            "verified_first_try": sum(r["status"] == "verified" for r in rows) / n,
            "verified_after_retry": sum(r["status"] == "verified_after_retry" for r in rows) / n,
            "withheld": sum(r["status"] == "failed" for r in rows) / n,
            "key_facts_found": (sum(r["facts_found"] for r in fact_rows) / facts_total) if facts_total else None,
            "correct_refusals": (sum(r["refused"] for r in refusal_rows) / len(refusal_rows)) if refusal_rows else None,
        }
    )
    return summary


def pct(value) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--answers", action="store_true", help="also run full answers (uses the model API)")
    parser.add_argument("--answers-only", action="store_true", help="run only the answers, skip retrieval metrics")
    parser.add_argument("--pause", type=float, default=10.0, help="seconds between answer calls")
    args = parser.parse_args()
    run_answers = args.answers or args.answers_only

    questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    version = active_version()
    print(f"{len(questions)} questions, prompt version {version}\n")

    output = {"timestamp": datetime.now().isoformat(timespec="seconds"), "prompt_version": version}

    if not args.answers_only:
        retrieval = evaluate_retrieval(questions)
        output["retrieval"] = retrieval
        print("RETRIEVAL (is the answer page in the top 5?)")
        print(f"{'mode':8} {'hit@1':>6} {'hit@5':>6} {'MRR':>6}")
        for mode, m in retrieval.items():
            print(f"{mode:8} {m['hit_at_1']:>6.0%} {m['hit_at_5']:>6.0%} {m['mrr']:>6.2f}")
        print("\nMISSES for the full pipeline (rerank)")
        for miss in retrieval["rerank"]["misses"]:
            print(f"{miss['id']}: {miss['question']}")
            print("    got: " + ", ".join(miss["retrieved"]))

    if run_answers:
        print("\nRunning answers...")
        rows = evaluate_answers(questions, args.pause)
        summary = summarize_answers(rows)
        output["answers"] = rows
        output["answer_summary"] = summary
        print("\nANSWERS")
        print(f"passed citation check first try: {pct(summary.get('verified_first_try'))}")
        print(f"passed after one retry:          {pct(summary.get('verified_after_retry'))}")
        print(f"withheld (failed the check):     {pct(summary.get('withheld'))}")
        print(f"key facts found:                 {pct(summary.get('key_facts_found'))}")
        print(f"unanswerable correctly refused:  {pct(summary.get('correct_refusals'))}")
        print(f"questions that errored:          {summary['errors']}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}-{version}.json"
    path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"\nSaved to {path}")


if __name__ == "__main__":
    main()