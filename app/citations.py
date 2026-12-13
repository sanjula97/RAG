import re
from dataclasses import dataclass, field

_CITATION = re.compile(r"\[(\d+)\]")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_GROUPED = re.compile(r"\[(\d+(?:\s*,\s*\d+)+)\]")

REFUSAL_PHRASES = (
    "could not find", "couldn't find", "cannot find", "can't find",
    "do not contain", "does not contain", "don't contain",
    "no information", "not found in the provided",
    "not covered in the provided", "not mentioned in the provided",
)
DISCLAIMER_WORDS = (
    "consult", "health professional", "healthcare professional",
    "clinician", "eye-care professional", "not a substitute", "medical advice",
)


def normalize(answer: str) -> str:
    """Turn odd citation styles into plain [1][2]."""
    answer = re.sub(r"【(\d+)[^】]*】", r"[\1]", answer)         # 【1†L1-L5】 or 【1】
    answer = re.sub(r"\[(\d+)†[^\]]*\]", r"[\1]", answer)        # [1†L1-L5]
    answer = _GROUPED.sub(
        lambda m: "".join(f"[{n.strip()}]" for n in m.group(1).split(",")), answer
    )                                                            # [1, 2] -> [1][2]
    return answer


def _numbers(text: str) -> set[str]:
    return set(_NUMBER.findall(text))


def _numbers_in_answer(answer: str) -> set[str]:
    text = _CITATION.sub("", answer)
    text = re.sub(r"(?m)^\s*\d+[.)]\s+", "", text)  # ignore list numbering like "1. "
    return _numbers(text)


def _is_refusal(answer: str) -> bool:
    text = answer.lower().replace("’", "'")
    return any(phrase in text for phrase in REFUSAL_PHRASES)


@dataclass
class CitationReport:
    cited: set[int] = field(default_factory=set)
    invalid: list[int] = field(default_factory=list)
    unsupported_numbers: list[str] = field(default_factory=list)
    uncited_blocks: list[str] = field(default_factory=list)
    is_refusal: bool = False
    hard_problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.hard_problems


def check_answer(answer: str, chunks: list[dict], question: str = "") -> CitationReport:
    report = CitationReport()
    report.cited = {int(n) for n in _CITATION.findall(answer)}
    report.invalid = sorted(n for n in report.cited if not 1 <= n <= len(chunks))
    report.is_refusal = _is_refusal(answer)
    valid = report.cited - set(report.invalid)

    if report.invalid:
        report.hard_problems.append(f"cites source numbers that do not exist: {report.invalid}")
    if not report.cited and not report.is_refusal:
        report.hard_problems.append("contains no citations")

    # Every number in the answer must appear in at least one cited source
    # (or in the question itself).
    if valid:
        allowed = _numbers(question)
        for n in valid:
            allowed |= _numbers(chunks[n - 1]["text"])
        missing = _numbers_in_answer(answer) - allowed
        report.unsupported_numbers = sorted(missing, key=float)
        if report.unsupported_numbers:
            report.hard_problems.append(
                f"mentions numbers not found in the cited sources: {report.unsupported_numbers}"
            )

    # Soft check: long paragraphs with no citation at all
    if not report.is_refusal:
        for block in re.split(r"\n\s*\n", answer):
            lines = [l for l in block.splitlines() if not l.strip().startswith("|")]
            body = " ".join(lines).strip()
            if (
                len(body.split()) >= 8
                and not _CITATION.search(body)
                and not any(w in body.lower() for w in DISCLAIMER_WORDS)
            ):
                report.uncited_blocks.append(body[:80] + "...")

    return report