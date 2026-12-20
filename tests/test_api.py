from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.api as api
import app.ratelimit as ratelimit
from app.answering import AnswerResult
from app.citations import CitationReport

# Not used as a context manager, so the startup warm-up is skipped
client = TestClient(api.app)

CHUNK = {
    "source": "RAG1.pdf", "page_start": 23, "page_end": 23,
    "score": 1.5, "text": "Moderate NPDR: every 6 months.",
}


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.setattr(api, "get_settings", lambda: SimpleNamespace(api_key=""))
    monkeypatch.setattr(api, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(api, "question_for_log", lambda question: question)
    monkeypatch.setattr(ratelimit, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(ratelimit, "get_settings", lambda: SimpleNamespace(rate_limit_per_minute=1000))
    ratelimit._hits.clear()


def fake_pipeline(monkeypatch, status="verified"):
    report = CitationReport(cited={1})
    monkeypatch.setattr(api, "retrieve", lambda question: [CHUNK])
    monkeypatch.setattr(
        api, "answer_question",
        lambda question, chunks: AnswerResult("Every 6 months [1].", status, report, 1),
    )
    monkeypatch.setattr(api, "active_version", lambda: "v1")


def test_rejects_too_short_question():
    response = client.post("/query", json={"question": "hi"})
    assert response.status_code == 422


def test_requires_key_when_one_is_configured(monkeypatch):
    monkeypatch.setattr(api, "get_settings", lambda: SimpleNamespace(api_key="secret"))
    body = {"question": "How often is screening needed?"}
    assert client.post("/query", json=body).status_code == 401
    assert client.post("/query", json=body, headers={"X-API-Key": "wrong"}).status_code == 401


def test_query_response_shape(monkeypatch):
    fake_pipeline(monkeypatch)
    response = client.post("/query", json={"question": "How often for moderate NPDR?"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "verified"
    assert body["citation_check"]["passed"] is True
    assert body["sources"][0]["cited"] is True
    assert body["sources"][0]["source"] == "RAG1.pdf"


def test_query_logs_an_event(monkeypatch):
    fake_pipeline(monkeypatch)
    events = []
    monkeypatch.setattr(api, "log_event", lambda event, **fields: events.append((event, fields)))
    client.post("/query", json={"question": "How often for moderate NPDR?"})
    name, fields = events[0]
    assert name == "query"
    assert fields["status"] == "verified"
    assert fields["cited_pages"] == ["RAG1.pdf p.23-23"]


def test_provider_error_becomes_503(monkeypatch):
    monkeypatch.setattr(api, "retrieve", lambda question: [CHUNK])

    def boom(question, chunks):
        raise RuntimeError("Groq rate limit reached.")

    monkeypatch.setattr(api, "answer_question", boom)
    response = client.post("/query", json={"question": "How often for moderate NPDR?"})
    assert response.status_code == 503