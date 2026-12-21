# -*- coding: utf-8 -*-
import json
import tempfile

import pytest

from cache_store import CacheStore
from mapper import match_brand, match_rule
from mock_data import MockGenRankClient
from report_builder import (ATTRIBUTION, FIXED_NOTICE, ValidationError, build_report,
                            sanitize_transactions)
from snapshot_service import SnapshotService


@pytest.fixture()
def snapshot():
    cache = CacheStore(tempfile.mkdtemp())
    return SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache).get_snapshot()


def test_mapper_handles_demo_merchants():
    assert match_rule("스타벅스")["id"] == "coffee"
    assert match_rule("쿠팡이츠")["id"] == "delivery"
    assert match_rule("쿠팡")["id"] == "ecommerce"
    assert match_rule("무신사 스탠다드")["id"] == "fashion"
    assert match_rule("유니클로")["id"] == "fashion"
    assert match_rule("유튜브 프리미엄")["id"] == "ott"
    assert match_rule("KT 통신요금")["id"] == "telecom"
    assert match_rule("교보문고") is None
    assert match_rule("카페 온도")["id"] == "coffee"
    assert match_brand("KT 통신요금", match_rule("KT 통신요금"))["slug"] == "kt"
    assert match_brand("SKT 통신요금", match_rule("SKT 통신요금"))["slug"] == "skt"
    assert match_brand("무신사 스탠다드", match_rule("무신사 스탠다드"))["slug"] == "musinsa-standard"
    assert match_brand("카페 온도", match_rule("카페 온도")) is None


def test_report_with_demo_120_has_required_fields(snapshot, demo_items):
    report = build_report(demo_items, snapshot)
    assert report["ok"] is True
    assert report["sample"] is True
    assert report["mode"] == "sample"
    assert report["week_start"] == "2026-12-20"
    assert report["attribution"] == ATTRIBUTION
    assert report["attribution"]["label"] == "출처: GenRank.com"
    assert report["fixed_notice"] == "AI 추천 언급 순위이며 품질·판매 순위 아님"
    assert report["summary"]["expense_count"] == 120
    assert report["summary"]["categories_analyzed"] == 6
    assert len(report["categories"]) == 6
    for cat in report["categories"]:
        assert cat["attribution"]["label"] == "출처: GenRank.com"
        assert cat["week_start"]
        assert cat["fixed_notice"] == FIXED_NOTICE
        assert cat["top1"] and cat["top1"]["rank"] == 1
        assert len(cat["surface_leaders"]) == 6
        assert cat["my_brands"]
        assert 0 <= cat["top1_share_pct"] <= 100
        assert 0 <= cat["top3_share_pct"] <= 100
    # SKT(1위)와 KT(2위)를 혼동하지 않는다
    telecom = next(c for c in report["categories"] if c["id"] == "telecom")
    assert telecom["top1"]["name"] == "SKT"
    assert telecom["top1_spend"] == 0
    assert telecom["top1_share_pct"] == 0
    assert telecom["my_brands"][0]["name"] == "KT"
    assert telecom["my_brands"][0]["rank"] == 2
    # 패션·의류: AI 1위 유니클로, 내 소비는 노스페이스 중심
    fashion = next(c for c in report["categories"] if c["id"] == "fashion")
    assert fashion["top1"]["name"] == "유니클로"
    assert fashion["top1_share_pct"] == 0
    assert fashion["my_top_brand"] == "노스페이스"
    # 서비스별 1위가 갈리는 카테고리가 있다
    assert any(c["surface_split"] for c in report["categories"])
    # 매칭 없는 지출(16건)은 따로 묶인다
    assert report["unmatched"]["count"] == 16
    assert report["unmatched"]["amount"] > 0
    assert report["insights"]
    assert report["not_covered"] == []
    assert report["warnings"] == []


def test_report_only_uses_categories_in_snapshot():
    cache = CacheStore(tempfile.mkdtemp())
    svc = SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache,
                          category_ids=["coffee", "delivery"])
    snap = svc.get_snapshot()
    assert list(snap["categories"]) == ["coffee", "delivery"]
    demo = json.loads(open("data/demo_transactions.json", encoding="utf-8").read())["items"]
    report = build_report(demo, snap)
    assert {c["id"] for c in report["categories"]} == {"coffee", "delivery"}
    not_covered_ids = {c["id"] for c in report["not_covered"]}
    assert {"ecommerce", "fashion", "ott", "telecom"} <= not_covered_ids


def test_sanitize_transactions_rejects_bad_input():
    with pytest.raises(ValidationError):
        sanitize_transactions("not a list")
    with pytest.raises(ValidationError):
        sanitize_transactions([{"name": "x", "amount": 1000}] * 2001)
    clean, skipped = sanitize_transactions([
        {"name": "스타벅스", "amount": "6100", "date": "2026-12-01", "type": "expense"},
        {"name": "", "amount": 1000},
        {"name": "좋은상점", "amount": -5},
        {"name": "월급", "amount": 2850000, "type": "income", "date": "2026-12-10"},
    ])
    assert len(clean) == 2
    assert skipped == 2
    assert clean[1]["type"] == "income"


def test_empty_transactions_raise_validation():
    cache = CacheStore(tempfile.mkdtemp())
    snap = SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache).get_snapshot()
    with pytest.raises(ValidationError):
        build_report([], snap)
