from dataclasses import dataclass

from app.citations import CitationReport, check_answer, normalize
from app.generator import generate_answer

MAX_ATTEMPTS = 2

FALLBACK = (
    "I couldn't produce an answer that is properly supported by the documents, "
    "so I'm not showing one. The most relevant passages are listed below; "
    "please check them directly."
)


@dataclass
class AnswerResult:
    text: str
    status: str  # "verified", "verified_after_retry" or "failed"
    report: CitationReport
    attempts: int


def answer_question(question: str, chunks: list[dict]) -> AnswerResult:
    feedback = None
    report = CitationReport()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        text = normalize(generate_answer(question, chunks, feedback))
        report = check_answer(text, chunks, question)
        if report.ok:
            status = "verified" if attempt == 1 else "verified_after_retry"
            return AnswerResult(text, status, report, attempt)
        feedback = "; ".join(report.hard_problems)
    return AnswerResult(FALLBACK, "failed", report, MAX_ATTEMPTS)