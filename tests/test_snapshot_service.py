# -*- coding: utf-8 -*-
import json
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


class LiveOriginMockClient(MockGenRankClient):
    """mock 응답을 쓰지만 실 API 클라이언트처럼 is_mock=False인 스텁(실측 스냅샷 자리)."""

    is_mock = False


def test_previous_week_snapshot_is_served_when_this_week_unavailable(tmp_path):
    cache = CacheStore(tmp_path / "cache")
    # 직전 주 스냅샷을 미리 저장 — 실 API 스냅샷(출처 live_api)이어야 실 모드에서 대체 스냅샷으로 쓴다.
    old = SnapshotService(LiveOriginMockClient(week_start="2026-12-13"), cache)
    old_snap = old.get_snapshot()
    key = "snapshot:ko:2026-12-13"
    stored = cache.read(key)
    assert stored["week_start"] == "2026-12-13"
    assert stored["origin"] == "live_api"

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


def test_sample_snapshot_uses_separate_cache_and_never_mislabeled_as_live(tmp_path):
    cache = CacheStore(tmp_path / "cache")
    # 실측 스냅샷(2026-12-20)이 캐시에 있는 상태에서 샘플 모드로 읽어도 실측 캐시를 읽지 않는다.
    live = SnapshotService(LiveOriginMockClient(week_start="2026-12-20"), cache)
    live_snap = live.get_snapshot()
    assert live_snap["origin"] == "live_api" and live_snap["sample"] is False
    live_raw = json.dumps(cache.read("snapshot:ko:2026-12-20"), sort_keys=True)

    sample = SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache)
    s = sample.get_snapshot()
    assert s["origin"] == "sample_mock" and s["sample"] is True
    # 샘플 스냅샷은 별도 키에 저장되고 실측 캐시 원문은 바뀌지 않는다.
    assert cache.read("snapshot:ko:2026-12-20:sample")["origin"] == "sample_mock"
    assert json.dumps(cache.read("snapshot:ko:2026-12-20"), sort_keys=True) == live_raw
    assert sample.peek_snapshot()["origin"] == "sample_mock"
    assert live.peek_snapshot()["origin"] == "live_api"


def test_legacy_sample_cache_under_live_key_is_not_reused(tmp_path):
    cache = CacheStore(tmp_path / "cache")
    # 예전 버전이 실 키 위치에 남긴 샘플 스냅샷(sample=True, origin 없음)은 실 모드에서 쓰지 않는다.
    legacy = {"language": "ko", "week_start": "2026-12-20", "previous_week": "2026-12-13",
              "built_at": "2026-12-20T00:00:00Z", "sample": True, "models": None,
              "categories": {"coffee": {"id": "coffee", "key": "products-food-coffee"}},
              "errors": []}
    cache.write("snapshot:ko:2026-12-20", legacy)
    svc = SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache)
    assert svc.peek_snapshot() is None
    snap = svc.get_snapshot()
    assert snap["origin"] == "sample_mock"
    assert len(snap["categories"]) == 6


def test_parse_category_ids_filters_unknown():
    assert parse_category_ids("coffee, nope, ott") == ["coffee", "ott"]
    assert parse_category_ids("", {}) == [
        "coffee", "delivery", "ecommerce", "fashion", "ott", "telecom"]


def test_cached_snapshot_keeps_built_at_and_records_checked_at(tmp_path):
    # 캐시를 그대로 재사용해도 "스냅샷 생성 시각"은 원래 값을 유지해야 한다(출처 표기가 거짓이 되지 않게).
    cache = CacheStore(tmp_path / "cache")
    svc = SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache)
    first = svc.get_snapshot()
    second = svc.get_snapshot()
    assert second["built_at"] == first["built_at"]
    assert second.get("checked_at")
    assert second["origin"] == "sample_mock"
