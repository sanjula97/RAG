import json
from collections import Counter
from pathlib import Path

LOG_PATH = Path("logs/app.jsonl")


def percentile(values: list[int], p: int) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]


def main() -> None:
    if not LOG_PATH.exists():
        print("No log file yet. Start the API and send a request first.")
        return

    lines = LOG_PATH.read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines if line.strip()]
    queries = [e for e in events if e["event"] == "query"]
    errors = [e for e in events if e["event"] == "query_error"]
    limited = [e for e in events if e["event"] == "rate_limited"]

    print(f"Log events: {len(events)}")
    print(f"Answered requests: {len(queries)}   errors: {len(errors)}   rate-limited: {len(limited)}")
    if not queries:
        return

    statuses = Counter(e["status"] for e in queries)
    print("\nStatus:")
    for status, n in statuses.most_common():
        print(f"  {status:22} {n:4}  ({n / len(queries):.0%})")

    latencies = [e["latency_ms"] for e in queries]
    print(f"\nLatency ms: median {percentile(latencies, 50)}, p95 {percentile(latencies, 95)}, max {max(latencies)}")
    retrieval = [e["retrieval_ms"] for e in queries]
    answer = [e["answer_ms"] for e in queries]
    print(f"  retrieval median {percentile(retrieval, 50)}   answering median {percentile(answer, 50)}")

    pages = Counter(p for e in queries for p in e["cited_pages"])
    print("\nMost cited pages:")
    for page, n in pages.most_common(5):
        print(f"  {page:24} {n}")

    slowest = sorted(queries, key=lambda e: e["latency_ms"], reverse=True)[:3]
    print("\nSlowest requests:")
    for e in slowest:
        print(f"  {e['latency_ms']:6} ms  {e['status']:22} {e['question'][:60]}")

    if errors:
        print("\nRecent errors:")
        for e in errors[-3:]:
            print(f"  {e['time']}  {e['error'][:80]}")


if __name__ == "__main__":
    main()