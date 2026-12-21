# -*- coding: utf-8 -*-
import pytest

from cache_store import CacheStore
from genrank_client import GenRankClient, GenRankError


class FakeResponse:
    def __init__(self, status_code=200, body=None, headers=None, text=""):
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}
        self.text = text

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        if not self.responses:
            raise AssertionError("unexpected extra request")
        return self.responses.pop(0)


def make_client(tmp_path, responses):
    cache = CacheStore(tmp_path / "cache")
    session = FakeSession(responses)
    client = GenRankClient(api_key="test-key-not-real", base_url="https://example.invalid/api/v2",
                           language="ko", cache=cache, session=session)
    return client, cache, session


def test_get_sends_auth_language_and_caches_etag(tmp_path):
    body = {"meta": {"generated_at": "2026-12-20T00:00:00Z"}, "rankings": []}
    client, cache, session = make_client(tmp_path, [
        FakeResponse(200, body, headers={"ETag": '"abc123"', "X-RateLimit-Remaining": "9"}),
        FakeResponse(304, None, headers={"ETag": '"abc123"'}),
    ])
    out1, meta1 = client.get("/categories/x/rankings", {"limit": 5})
    assert out1 == body
    assert meta1["from_cache"] is False
    call = session.calls[0]
    assert call["headers"]["Authorization"] == "Bearer test-key-not-real"
    assert call["params"]["language"] == "ko"
    assert call["params"]["limit"] == 5
    assert call["url"] == "https://example.invalid/api/v2/categories/x/rankings"

    out2, meta2 = client.get("/categories/x/rankings", {"limit": 5})
    assert out2 == body
    assert meta2["from_cache"] is True
    assert meta2["not_modified"] is True
    assert session.calls[1]["headers"]["If-None-Match"] == '"abc123"'
    # 한도 상태가 캐시에 기록된다(비밀값 없음)
    assert cache.read_rate_state().get("header_remaining_minute") == 9


def test_api_key_is_never_in_repr_or_cache_files(tmp_path):
    client, cache, _ = make_client(tmp_path, [FakeResponse(200, {"ok": 1})])
    client.get("/runs", {"weeks": 1})
    assert "test-key-not-real" not in repr(client)
    for path in (tmp_path / "cache").glob("*.json"):
        assert "test-key-not-real" not in path.read_text(encoding="utf-8")


def test_429_raises_with_retry_after_and_code(tmp_path):
    client, _, _ = make_client(tmp_path, [
        FakeResponse(429, {"error": "Too many requests", "code": "RATE_LIMITED"},
                     headers={"Retry-After": "60"}),
    ])
    with pytest.raises(GenRankError) as excinfo:
        client.get("/categories/x/rankings")
    err = excinfo.value
    assert err.status == 429
    assert err.code == "RATE_LIMITED"
    assert err.retry_after == 60
    assert err.to_dict()["retry_after"] == 60


def test_404_week_not_measured_code(tmp_path):
    client, _, _ = make_client(tmp_path, [
        FakeResponse(404, {"error": "Nothing measured", "code": "WEEK_NOT_MEASURED"}),
    ])
    with pytest.raises(GenRankError) as excinfo:
        client.get("/categories/x/rankings", {"week": "2020-01-05"})
    assert excinfo.value.status == 404
    assert excinfo.value.code == "WEEK_NOT_MEASURED"


def test_stale_header_is_reported(tmp_path):
    client, _, _ = make_client(tmp_path, [
        FakeResponse(200, {"meta": {}, "runs": []}, headers={"X-GenRank-Stale": "2026-12-20T01:00:00Z"}),
    ])
    _, meta = client.get("/runs")
    assert meta["stale_since"] == "2026-12-20T01:00:00Z"


def test_empty_key_is_rejected():
    with pytest.raises(ValueError):
        GenRankClient(api_key="  ")


def test_cache_store_roundtrip(tmp_path):
    store = CacheStore(tmp_path / "c")
    assert store.read("a") is None
    store.write("a", {"n": 1})
    assert store.read("a") == {"n": 1}
    store.delete("a")
    assert store.read("a") is None
