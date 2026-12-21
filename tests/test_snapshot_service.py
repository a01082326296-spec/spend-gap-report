# -*- coding: utf-8 -*-
import tempfile

import pytest

from cache_store import CacheStore
from genrank_client import GenRankError
from mock_data import MockGenRankClient
from snapshot_service import SnapshotService, SnapshotUnavailable, parse_category_ids


class FailingClient:
    """모든 호출에 429를 돌려 주는 가짜 클라이언트."""

    is_mock = False

    def __init__(self, fail_runs=False):
        self.fail_runs = fail_runs
        self.calls = 0

    def get(self, path, params=None):
        self.calls += 1
        raise GenRankError(429, "RATE_LIMITED", "Too many requests", retry_after=42, path=path)


def test_mock_snapshot_is_incremental_and_cached():
    cache = CacheStore(tempfile.mkdtemp())
    client = MockGenRankClient(week_start="2026-12-20")
    svc = SnapshotService(client, cache)
    snap1 = svc.get_snapshot()
    calls_after_first = client.calls
    assert calls_after_first > 0
    assert snap1["week_start"] == "2026-12-20"
    assert snap1["previous_week"] == "2026-12-13"
    assert len(snap1["categories"]) == 6
    # 두 번째 호출은 캐시에서 바로 돌아오고 API를 부르지 않는다
    snap2 = svc.get_snapshot()
    assert client.calls == calls_after_first
    assert snap2["week_start"] == snap1["week_start"]
    # 피크(캐시 확인)도 API 호출 없이 동작
    assert svc.peek_snapshot()["week_start"] == "2026-12-20"


def test_rate_limit_raises_snapshot_unavailable_with_retry_after(tmp_path):
    cache = CacheStore(tmp_path / "cache")
    # latest_week()가 성공하도록 /runs만 mock에 맡기고 나머지는 실패시키는 클라이언트
    class RunsThenFail:
        is_mock = False

        def __init__(self):
            self.calls = 0

        def get(self, path, params=None):
            self.calls += 1
            if path == "/runs":
                body, _ = MockGenRankClient(week_start="2026-12-20").get(path, params)
                return body, {}
            raise GenRankError(429, "RATE_LIMITED", "Too many requests", retry_after=42)

    svc = SnapshotService(RunsThenFail(), cache)
    with pytest.raises(SnapshotUnavailable) as excinfo:
        svc.get_snapshot()
    err = excinfo.value
    assert err.status == 429
    assert err.retry_after == 42
    assert err.code == "RATE_LIMITED"
    assert err.errors and err.errors[0]["code"] == "RATE_LIMITED"


def test_previous_week_snapshot_is_served_when_this_week_unavailable(tmp_path):
    cache = CacheStore(tmp_path / "cache")
    # 직전 주 스냅샷을 미리 저장
    old = SnapshotService(MockGenRankClient(week_start="2026-12-13"), cache)
    old_snap = old.get_snapshot()
    key = "snapshot:ko:2026-12-13"
    stored = cache.read(key)
    assert stored["week_start"] == "2026-12-13"

    class RunsNewWeekThenFail:
        is_mock = False

        def get(self, path, params=None):
            if path == "/runs":
                body = {"meta": {}, "runs": [{"week_start": "2026-12-20", "status": "completed",
                                              "scope": "national", "language": "ko"}]}
                return body, {}
            raise GenRankError(503, "UNAVAILABLE", "Index busy", retry_after=5)

    svc = SnapshotService(RunsNewWeekThenFail(), cache)
    snap = svc.get_snapshot()
    assert snap["stale"] is True
    assert snap["week_start"] == "2026-12-13"
    assert snap["requested_week"] == "2026-12-20"
    assert old_snap["week_start"] == "2026-12-13"


def test_parse_category_ids_filters_unknown():
    assert parse_category_ids("coffee, nope, ott") == ["coffee", "ott"]
    assert parse_category_ids("", {}) == [
        "coffee", "delivery", "ecommerce", "fashion", "ott", "telecom"]
