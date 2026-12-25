# -*- coding: utf-8 -*-
"""v1.2.1 정정 테스트 — Cue #2829·비아 #2832 검증에서 나온 결함 2건 + 저우선 1건.

1) /how의 카테고리별 격차 기준(20%)과 코드(report_builder.CATEGORY_GAP_PCT) 일치 + 18%/20% 경계
2) /how 카테고리 key 표가 GENRANK_CATEGORY_KEYS override·스냅샷 확정 key(실제 적용 key)를 표시
3) 캐시 적중 시 checked_at을 저장본에도 함께 갱신
"""
import json

import pytest

from app import create_app
from cache_store import CacheStore
from mock_data import MockGenRankClient
from report_builder import CATEGORY_GAP_PCT, GAP_HIGH_PCT, GAP_MEDIUM_PCT, build_report
from snapshot_service import SnapshotService

DEFAULT_KEYS = (
    "products-food-coffee", "services-food", "software-ecommerce",
    "products-fashion", "software-entertainment-videostreaming", "services-telecom",
)


# ---------- 1. 카테고리별 격차 기준: 20% 미만, 경계 18% / 20% ----------

def _coffee_snapshot():
    return {
        "language": "ko", "week_start": "2026-12-20", "previous_week": "2026-12-13",
        "built_at": "2026-12-21T00:00:00Z", "sample": False, "origin": "live_api",
        "models": [], "errors": [],
        "categories": {
            "coffee": {
                "id": "coffee", "label": "커피 전문점", "key": "products-food-coffee",
                "name_ko": "커피", "week_start": "2026-12-20", "previous_week": "2026-12-13",
                "methodology_version": "7.2",
                "rankings": {"rankings": [
                    {"rank": 1, "name": "스타벅스", "slug": "스타벅스", "score": 95.4, "previous_rank": 1},
                    {"rank": 2, "name": "메가커피", "slug": "메가커피", "score": 47.6, "previous_rank": 3},
                ]},
                "matrix": {"surfaces": []}, "history": {}, "citations": {},
            }
        },
    }


def _coffee_gap_report(top1_amount: int, other_amount: int) -> dict:
    txns = [
        {"name": "스타벅스", "amount": top1_amount, "date": "2026-12-18", "type": "expense"},
        {"name": "메가커피", "amount": other_amount, "date": "2026-12-19", "type": "expense"},
    ]
    return build_report(txns, _coffee_snapshot())


def test_gap_threshold_constants_are_the_documented_ones():
    assert (GAP_HIGH_PCT, GAP_MEDIUM_PCT, CATEGORY_GAP_PCT) == (15, 35, 20)


def test_category_gap_18_percent_is_counted():
    # 180 / 1000 = 18% → 20% 미만이므로 '격차 큰 카테고리'로 센다(15% 기준이면 0곳이 되어 버린다).
    report = _coffee_gap_report(180, 820)
    cat = report["categories"][0]
    assert cat["top1_share_pct"] == 18
    assert report["summary"]["gap_category_count"] == 1
    assert report["discovery"]["gap_categories"] == 1
    assert report["summary"]["gap_category_threshold_pct"] == 20
    joined = "\n".join(report["insights"])
    assert "AI 1위 브랜드 지출 비중 20% 미만" in joined
    assert "1곳 중 1곳입니다" in joined


def test_category_gap_20_percent_boundary_is_not_counted():
    # 200 / 1000 = 20% → '20% 미만'이 아니므로 격차 큰 카테고리로 세지 않는다.
    report = _coffee_gap_report(200, 800)
    cat = report["categories"][0]
    assert cat["top1_share_pct"] == 20
    assert report["summary"]["gap_category_count"] == 0
    assert report["discovery"]["gap_categories"] == 0
    joined = "\n".join(report["insights"])
    assert "20% 미만" not in joined
    assert "200원(20%)" in joined  # 비중 자체는 20%로 표시


def test_how_page_states_the_same_category_gap_threshold_as_code(client):
    html = client.get("/how").get_data(as_text=True)
    # 카테고리별 격차 기준은 20% — 코드·발견 문장·README와 같은 수치.
    assert "카테고리별 AI 1위 브랜드 지출 비중 20% 미만" in html
    # 전체 격차 등급(15%·35%)은 유지하되, 카테고리별 판정을 '같은 기준(15%)'이라고 쓰지 않는다.
    assert "15% 미만 = 격차 큼" in html and "35% 미만 = 격차 보통" in html
    assert "같은 기준(1위 브랜드 지출 비중 15% 미만)" not in html
    assert "전체 격차 등급(15%·35%)과는 다른 기준" in html


# ---------- 2. /how 카테고리 key 표 — 실제 적용되는 effective key ----------

def test_how_page_shows_default_keys_without_override(client):
    html = client.get("/how").get_data(as_text=True)
    for key in DEFAULT_KEYS:
        assert key in html


def test_how_page_shows_override_keys_when_env_override_applied(tmp_path):
    override = {"coffee": "custom-coffee-key", "ott": "custom-video-streaming-key"}
    app = create_app({
        "GENRANK_API_KEY": "fake-key-value-should-not-leak",
        "GENRANK_API_BASE": "http://127.0.0.1:9/api/v2",
        "GENRANK_TIMEOUT": "0.3",
        "GENRANK_CACHE_DIR": str(tmp_path / "cache"),
        "GENRANK_CATEGORY_KEYS": json.dumps(override),
    })
    app.config.update(TESTING=True)
    resp = app.test_client().get("/how")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    # override한 카테고리는 override key가 보이고 기본 key는 사라진다(원문 링크도 override key).
    assert "custom-coffee-key" in html
    assert "custom-video-streaming-key" in html
    assert "products-food-coffee" not in html
    assert "software-entertainment-videostreaming" not in html
    # override하지 않은 카테고리는 규칙 기본 key 그대로.
    for key in ("services-food", "software-ecommerce", "products-fashion", "services-telecom"):
        assert key in html
    assert "fake-key-value-should-not-leak" not in html


def test_how_page_prefers_snapshot_resolved_key_over_rule_default(tmp_path):
    app = create_app({"GENRANK_FORCE_SAMPLE": "1", "GENRANK_SAMPLE_WEEK_START": "2026-12-20",
                      "GENRANK_CACHE_DIR": str(tmp_path / "cache")})
    app.config.update(TESTING=True)
    http = app.test_client()
    assert "products-food-coffee" in http.get("/how").get_data(as_text=True)

    # 스냅샷이 확정한 key가 규칙 기본 key와 다르면 그 key를 표시한다(override 없을 때).
    cache = CacheStore(tmp_path / "cache")
    snap = cache.read("snapshot:ko:2026-12-20:sample")
    assert snap["categories"]["coffee"]["key"] == "products-food-coffee"
    snap["categories"]["coffee"]["key"] = "resolved-coffee-key"
    cache.write("snapshot:ko:2026-12-20:sample", snap)

    html = http.get("/how").get_data(as_text=True)
    assert "resolved-coffee-key" in html
    assert "products-food-coffee" not in html
    # 다른 카테고리는 스냅샷 key 그대로.
    assert "services-food" in html


# ---------- 3. 캐시 적중 시 checked_at 저장본 갱신 ----------

def test_checked_at_is_persisted_when_cached_snapshot_is_reused(tmp_path):
    cache = CacheStore(tmp_path / "cache")
    first_svc = SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache)
    first = first_svc.get_snapshot()
    key = "snapshot:ko:2026-12-20:sample"

    stored = cache.read(key)
    stored["checked_at"] = "2000-01-01T00:00:00Z"
    cache.write(key, stored)

    # 프로세스 재시작처럼 캐시만 다시 읽는 새 서비스가 확인해도 저장본 checked_at이 함께 갱신된다.
    second_svc = SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache)
    second = second_svc.get_snapshot()
    stored_after = cache.read(key)

    assert second["built_at"] == first["built_at"]           # 생성 시각은 유지
    assert stored_after["built_at"] == first["built_at"]
    assert second["checked_at"] != "2000-01-01T00:00:00Z"
    assert stored_after["checked_at"] == second["checked_at"]  # 반환 객체 == 저장본
