from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import app.ratelimit as rl


def make_request(host="1.2.3.4", key=None):
    headers = {"x-api-key": key} if key else {}
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host=host))


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    rl._hits.clear()
    monkeypatch.setattr(rl, "get_settings", lambda: SimpleNamespace(rate_limit_per_minute=2))
    monkeypatch.setattr(rl, "log_event", lambda *args, **kwargs: None)


def test_blocks_after_the_limit():
    request = make_request()
    rl.rate_limit(request)
    rl.rate_limit(request)
    with pytest.raises(HTTPException) as error:
        rl.rate_limit(request)
    assert error.value.status_code == 429
    assert "Retry-After" in error.value.headers


def test_clients_are_counted_separately():
    first, second = make_request(host="1.1.1.1"), make_request(host="2.2.2.2")
    rl.rate_limit(first)
    rl.rate_limit(first)
    rl.rate_limit(second)  # a different client is not affected


def test_limit_zero_turns_it_off(monkeypatch):
    monkeypatch.setattr(rl, "get_settings", lambda: SimpleNamespace(rate_limit_per_minute=0))
    request = make_request()
    for _ in range(10):
        rl.rate_limit(request)