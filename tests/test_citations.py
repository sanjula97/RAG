from app.citations import check_answer, normalize

CHUNKS = [
    {"text": "Type 2 diabetes: first exam at diagnosis. No DR: every 1 year. Moderate NPDR: every 6 months."},
    {"text": "Severe NPDR: every 3 months."},
]


def test_normalize_odd_styles():
    assert normalize("Exam yearly 【1†L1-L5】 and 【2】.") == "Exam yearly [1] and [2]."
    assert normalize("See [1, 2].") == "See [1][2]."


def test_valid_answer_passes():
    answer = "Moderate NPDR needs follow-up every 6 months [1]."
    assert check_answer(answer, CHUNKS, "How often?").ok


def test_no_citation_fails():
    assert not check_answer("Follow-up is every 6 months.", CHUNKS).ok


def test_invalid_citation_fails():
    report = check_answer("Follow-up is every 6 months [7].", CHUNKS)
    assert report.invalid == [7]
    assert not report.ok


def test_refusal_without_citation_is_ok():
    report = check_answer("I could not find this in the provided documents.", CHUNKS)
    assert report.ok and report.is_refusal


def test_invented_number_fails():
    report = check_answer("Moderate NPDR needs follow-up every 9 months [1].", CHUNKS)
    assert not report.ok
    assert "9" in " ".join(report.hard_problems)