import json
from types import SimpleNamespace

import app.logging_setup as ls


def test_log_event_writes_one_json_line_and_hides_questions(tmp_path, monkeypatch):
    monkeypatch.setattr(
        ls, "get_settings", lambda: SimpleNamespace(log_dir=str(tmp_path), log_questions=False)
    )
    monkeypatch.setattr(ls, "_logger", None)

    ls.log_event("query", request_id="abc", question=ls.question_for_log("my private question"))

    line = (tmp_path / "app.jsonl").read_text(encoding="utf-8").strip().splitlines()[-1]
    record = json.loads(line)
    assert record["event"] == "query"
    assert record["request_id"] == "abc"
    assert "private" not in line