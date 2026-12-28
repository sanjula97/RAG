from types import SimpleNamespace

import pytest

import app.vectorstore as vs


@pytest.fixture(autouse=True)
def fresh_client_cache():
    vs.get_client.cache_clear()
    yield
    vs.get_client.cache_clear()


def test_uses_the_server_when_a_url_is_set(monkeypatch):
    calls = {}
    monkeypatch.setattr(vs, "QdrantClient", lambda **kwargs: calls.update(kwargs) or "client")
    monkeypatch.setattr(
        vs,
        "get_settings",
        lambda: SimpleNamespace(
            qdrant_url="https://x.cloud.qdrant.io:6333", qdrant_path="./x", qdrant_api_key="secret"
        ),
    )
    assert vs.get_client() == "client"
    assert calls == {"url": "https://x.cloud.qdrant.io:6333", "api_key": "secret"}


def test_no_key_means_no_api_key_is_sent(monkeypatch):
    calls = {}
    monkeypatch.setattr(vs, "QdrantClient", lambda **kwargs: calls.update(kwargs) or "client")
    monkeypatch.setattr(
        vs,
        "get_settings",
        lambda: SimpleNamespace(qdrant_url="http://qdrant:6333", qdrant_path="./x", qdrant_api_key=""),
    )
    vs.get_client()
    assert calls == {"url": "http://qdrant:6333", "api_key": None}


def test_uses_a_local_folder_when_no_url_is_set(monkeypatch):
    calls = {}
    monkeypatch.setattr(vs, "QdrantClient", lambda **kwargs: calls.update(kwargs) or "client")
    monkeypatch.setattr(
        vs,
        "get_settings",
        lambda: SimpleNamespace(qdrant_url="", qdrant_path="./x", qdrant_api_key=""),
    )
    vs.get_client()
    assert calls == {"path": "./x"}