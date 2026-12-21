# -*- coding: utf-8 -*-
"""GenRank 경계 케이스 테스트 — 루나 #2325 적대적 재검토 TOP3 보완.

1) 동률·누락 rank: 결정적 정렬(rank → score → 브랜드명)과 누락 경고
2) 빈 표면 / 전부 0 mentions: 첫 행을 1위로 오표기하지 않음
3) slug/별칭 매칭: 우선순위(완전 일치 > 정규화 일치 > 별칭)와 충돌 방어
"""
import copy
import json
import tempfile

import pytest

from cache_store import CacheStore
from mapper import (RULE_BY_ID, match_brand, match_brand_detail, match_rule,
                    match_row_brand, match_row_brand_detail)
from mock_data import MockGenRankClient
from report_builder import _row_matches_brand, _surface_leaders, build_report
from snapshot_service import SnapshotService


@pytest.fixture()
def base_snapshot():
    cache = CacheStore(tempfile.mkdtemp())
    return SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache).get_snapshot()


def _txn(name="스타벅스", amount=5000):
    return [{"name": name, "amount": amount, "date": "2026-12-01", "type": "expense"}]


def _make_snapshot(base, cid="coffee", rankings=None, matrix=None):
    snap = copy.deepcopy(base)
    cat = snap["categories"][cid]
    if rankings is not None:
        body = dict(cat.get("rankings") or {})
        body["rankings"] = rankings
        cat["rankings"] = body
    if matrix is not None:
        cat["matrix"] = matrix
    return snap


def _cat(report, cid="coffee"):
    return next(c for c in report["categories"] if c["id"] == cid)


# ---------- 1) 동률·누락 rank ----------

def test_tied_rank_sorted_deterministically_regardless_of_input_order(base_snapshot):
    rows = [
        {"rank": 1, "name": "나브랜드", "slug": "na", "score": 50, "previous_rank": 2},
        {"rank": 1, "name": "가브랜드", "slug": "ga", "score": 50, "previous_rank": 1},
        {"rank": 1, "name": "다브랜드", "slug": "da", "score": 80, "previous_rank": 3},
        {"rank": 2, "name": "라브랜드", "slug": "ra", "score": 99, "previous_rank": 4},
    ]
    expected = ["다브랜드", "가브랜드", "나브랜드", "라브랜드"]
    report_a = build_report(_txn(), _make_snapshot(base_snapshot, rankings=rows))
    report_b = build_report(_txn(), _make_snapshot(base_snapshot, rankings=list(reversed(rows))))
    cat_a, cat_b = _cat(report_a), _cat(report_b)
    assert [r["name"] for r in cat_a["rankings"]] == expected
    assert [r["name"] for r in cat_b["rankings"]] == expected
    assert cat_a["top1"]["name"] == "다브랜드"
    assert cat_b["top1"]["name"] == "다브랜드"
    assert cat_a["rankings"][0]["score"] == 80


def test_missing_rank_rows_sorted_last_and_warned(base_snapshot):
    rows = [
        {"name": "무순위", "slug": "none", "score": 500},
        {"rank": 2, "name": "이등", "slug": "two", "score": 90, "previous_rank": 1},
        {"rank": 1, "name": "일등", "slug": "one", "score": 95, "previous_rank": 2},
    ]
    report = build_report(_txn(), _make_snapshot(base_snapshot, rankings=rows))
    cat = _cat(report)
    assert [r["name"] for r in cat["rankings"]] == ["일등", "이등", "무순위"]
    assert [r["rank"] for r in cat["rankings"]] == [1, 2, None]
    assert cat["top1"]["name"] == "일등"
    assert any("rank" in w and "커피" in w for w in report["warnings"])
    assert any("rank" in w for w in cat["warnings"])


def test_all_missing_or_string_ranks_are_normalized_and_deterministic(base_snapshot):
    rows = [
        {"name": "에이", "score": 10},
        {"name": "비", "score": 30},
        {"name": "씨", "score": 20},
    ]
    report = build_report(_txn(), _make_snapshot(base_snapshot, rankings=rows))
    cat = _cat(report)
    assert [r["name"] for r in cat["rankings"]] == ["비", "씨", "에이"]
    assert all(r["rank"] is None for r in cat["rankings"])
    assert cat["top1"]["name"] == "비"
    assert any("rank" in w for w in report["warnings"])

    rows_str = [
        {"rank": "2", "name": "이등", "slug": "two", "score": 90},
        {"rank": "1", "name": "일등", "slug": "one", "score": 95},
    ]
    report2 = build_report(_txn(), _make_snapshot(base_snapshot, rankings=rows_str))
    cat2 = _cat(report2)
    assert [r["name"] for r in cat2["rankings"]] == ["일등", "이등"]
    assert [r["rank"] for r in cat2["rankings"]] == [1, 2]


def test_surface_leader_tie_is_deterministic(base_snapshot):
    surfaces = [{"model_id": "m1", "name": "서피스1", "weight": 0.5}]
    rows = [
        {"rank": 2, "name": "나", "slug": "na", "cells": [{"model_id": "m1", "mentions": 10, "trials": 20}]},
        {"rank": 2, "name": "가", "slug": "ga", "cells": [{"model_id": "m1", "mentions": 10, "trials": 20}]},
        {"rank": None, "name": "가나", "slug": "gana", "cells": [{"model_id": "m1", "mentions": 10, "trials": 20}]},
    ]
    leaders_a = _surface_leaders({"surfaces": surfaces, "rows": rows})
    leaders_b = _surface_leaders({"surfaces": surfaces, "rows": list(reversed(rows))})
    assert leaders_a[0]["brand"] == "가"
    assert leaders_b[0]["brand"] == "가"


# ---------- 2) 빈 표면 / 전부 0 mentions ----------

def test_empty_and_zero_mention_surfaces_return_no_leader(base_snapshot):
    surfaces = [
        {"model_id": "m1", "name": "서피스1", "weight": 0.4},
        {"model_id": "m2", "name": "서피스2", "weight": 0.3},
        {"model_id": "m3", "name": "서피스3", "weight": 0.3},
    ]
    rows = [
        {"rank": 1, "name": "첫행", "slug": "first", "cells": [
            {"model_id": "m1", "mentions": 5, "trials": 20},
            {"model_id": "m2", "mentions": 0, "trials": 20},
        ]},
        {"rank": 2, "name": "둘째행", "slug": "second", "cells": [
            {"model_id": "m1", "mentions": 12, "trials": 20},
            {"model_id": "m2", "mentions": 0, "trials": 20},
        ]},
    ]
    report = build_report(_txn(), _make_snapshot(base_snapshot,
                                                 matrix={"surfaces": surfaces, "rows": rows}))
    cat = _cat(report)
    leaders = cat["surface_leaders"]
    assert len(leaders) == 3
    assert leaders[0]["brand"] == "둘째행" and leaders[0]["available"] is True
    assert leaders[1]["brand"] is None and leaders[1]["available"] is False
    assert leaders[1]["label"] == "측정된 언급 없음"
    assert leaders[1]["reason"] == "no_mentions"
    assert leaders[2]["brand"] is None and leaders[2]["available"] is False
    assert leaders[2]["reason"] == "empty_surface"
    assert cat["distinct_surface_leaders"] == ["둘째행"]
    assert cat["surface_split"] is False
    assert any("1위로 표시하지 않습니다" in w for w in report["warnings"])


def test_all_zero_mentions_never_marks_first_row_as_leader(base_snapshot):
    surfaces = [{"model_id": "m1", "name": "서피스1"}, {"model_id": "m2", "name": "서피스2"}]
    rows = [
        {"rank": 1, "name": "첫행", "slug": "first", "cells": [
            {"model_id": "m1", "mentions": 0, "trials": 20},
            {"model_id": "m2", "mentions": 0, "trials": 20}]},
        {"rank": 2, "name": "둘째행", "slug": "second", "cells": [
            {"model_id": "m1", "mentions": 0, "trials": 20},
            {"model_id": "m2", "mentions": 0, "trials": 20}]},
    ]
    report = build_report(_txn(), _make_snapshot(base_snapshot,
                                                 matrix={"surfaces": surfaces, "rows": rows}))
    cat = _cat(report)
    for leader in cat["surface_leaders"]:
        assert leader["brand"] is None
        assert leader["mentions"] == 0
        assert leader["available"] is False
        assert leader["label"] == "측정된 언급 없음"
    assert cat["distinct_surface_leaders"] == []
    assert cat["surface_split"] is False
    assert any("1위로 표시하지 않습니다" in w for w in report["warnings"])
    assert all("None" not in line for line in report["insights"])


def test_empty_rankings_and_missing_matrix_fields_are_handled(base_snapshot):
    snap = _make_snapshot(base_snapshot, rankings=[], matrix={})
    report = build_report(_txn(), snap)
    cat = _cat(report)
    assert cat["top1"] is None
    assert cat["rankings"] == []
    assert cat["surface_leaders"] == []
    assert cat["distinct_surface_leaders"] == []
    assert cat["surface_split"] is False
    assert cat["my_brands"] and all(b["rank"] is None and not b["in_ranking"]
                                    for b in cat["my_brands"])
    assert report["summary"]["top1_alignment_pct"] == 0
    assert any("순위 응답이 비어" in w for w in report["warnings"])
    assert any("matrix 표면 정보가 없어" in w for w in report["warnings"])
    assert all("None" not in line for line in report["insights"])


def test_demo_snapshot_surfaces_are_all_available(base_snapshot):
    with open("data/demo_transactions.json", encoding="utf-8") as fh:
        demo = json.load(fh)["items"]
    report = build_report(demo, base_snapshot)
    assert report["warnings"] == []
    assert all(s["available"] for c in report["categories"] for s in c["surface_leaders"])
    assert all(len(c["surface_leaders"]) == 6 for c in report["categories"])


# ---------- 3) slug/별칭 매칭 우선순위와 충돌 방어 ----------

def test_match_brand_priority_and_ascii_boundary():
    tel = RULE_BY_ID["telecom"]
    cof = RULE_BY_ID["coffee"]

    d = match_brand_detail("KT", tel)
    assert d["brand"]["slug"] == "kt" and d["tier"] == 0  # 완전 일치
    d = match_brand_detail("SKT 통신요금", tel)
    assert d["brand"]["slug"] == "skt" and d["tier"] == 2  # 별칭 부분 일치
    assert match_brand_detail("KT 통신요금", tel)["brand"]["slug"] == "kt"
    assert match_brand_detail("LG U+", tel)["brand"]["slug"] == "lgu-plus"
    assert match_brand_detail("LG유플러스 통신요금", tel)["brand"]["slug"] == "lgu-plus"
    # 'SKT' 안의 'KT'는 ASCII 경계 위반으로 KT에 잡히지 않는다
    assert match_brand_detail("SKT", tel)["brand"]["slug"] == "skt"
    assert match_brand("Blacktie", tel) is None
    assert match_rule("Rocktown") is None
    # 영문 지점명이 공백으로 이어지면 경계를 통과한다
    assert match_brand("Starbucks Gangnam", cof)["slug"] == "starbucks"
    assert match_brand("카페 온도", cof) is None

    # 정규화 일치(tier 1)가 더 짧은 별칭 부분 일치(tier 2)보다 우선
    rule = {"id": "x", "brands": [
        {"slug": "space-brand", "name": "스타 벅스", "aliases": ["스타 벅스"]},
        {"slug": "short-alias", "name": "스타", "aliases": ["스타"]},
    ]}
    d2 = match_brand_detail("스타벅스", rule)
    assert d2["brand"]["slug"] == "space-brand"
    assert d2["tier"] == 1

    # 완전 일치(tier 0)가 더 긴? 아니 다른 브랜드의 부분 일치보다 우선
    rule_exact = {"id": "y", "brands": [
        {"slug": "long-sub", "name": "에이커피", "aliases": ["에이커피"]},
        {"slug": "exact", "name": "커피", "aliases": ["커피"]},
    ]}
    d3 = match_brand_detail("에이커피", rule_exact)
    assert d3["brand"]["slug"] == "long-sub" and d3["tier"] == 0


def test_match_brand_conflict_returns_none():
    rule = {"id": "dup", "brands": [
        {"slug": "dup-a", "name": "공통브랜드", "aliases": ["공통"]},
        {"slug": "dup-b", "name": "공통브랜드2", "aliases": ["공통"]},
    ]}
    d = match_brand_detail("공통", rule)
    assert d["brand"] is None
    assert set(d["ambiguous"]) == {"공통브랜드", "공통브랜드2"}
    assert match_brand("공통", rule) is None

    rule2 = {"id": "dup2", "brands": [
        {"slug": "sub-a", "name": "브랜드에이", "aliases": ["가나다"]},
        {"slug": "sub-b", "name": "브랜드비", "aliases": ["가나다"]},
    ]}
    d2 = match_brand_detail("가나다 매장", rule2)
    assert d2["brand"] is None
    assert set(d2["ambiguous"]) == {"브랜드에이", "브랜드비"}


def test_match_row_brand_slug_name_conflict_and_aliases():
    tel = RULE_BY_ID["telecom"]
    assert match_row_brand({"slug": "kt", "name": "KT"}, tel)["slug"] == "kt"
    assert match_row_brand({"slug": "skt", "name": "SKT"}, tel)["slug"] == "skt"
    assert match_row_brand({"slug": "sk텔레콤", "name": "SK텔레콤"}, tel)["slug"] == "skt"
    assert match_row_brand({"slug": "kt-m모바일", "name": "KT M모바일"}, tel)["slug"] == "kt"
    assert match_row_brand({"name": "KT"}, tel)["slug"] == "kt"
    assert match_row_brand({"slug": "kt", "name": "SKT"}, tel) is None
    d = match_row_brand_detail({"slug": "kt", "name": "SKT"}, tel)
    assert set(d["ambiguous"]) == {"KT", "SKT"}
    assert match_row_brand({}, tel) is None
    assert match_row_brand("not a dict", tel) is None


def test_report_row_matching_discards_conflicting_rows():
    tel = RULE_BY_ID["telecom"]
    skt_b = next(b for b in tel["brands"] if b["slug"] == "skt")
    kt_b = next(b for b in tel["brands"] if b["slug"] == "kt")
    assert _row_matches_brand({"slug": "kt", "name": "KT"}, kt_b, tel) is True
    assert _row_matches_brand({"slug": "kt", "name": "KT"}, skt_b, tel) is False
    assert _row_matches_brand({"slug": "kt", "name": "SKT"}, kt_b, tel) is False
    assert _row_matches_brand({"slug": "kt", "name": "SKT"}, skt_b, tel) is False


def test_report_skips_brand_cross_match_between_skt_and_kt(base_snapshot):
    txns = [
        {"name": "SKT 통신요금", "amount": 50000, "date": "2026-12-01", "type": "expense"},
        {"name": "KT 통신요금", "amount": 30000, "date": "2026-12-01", "type": "expense"},
    ]
    report = build_report(txns, base_snapshot)
    tel = _cat(report, "telecom")
    by_name = {b["name"]: b for b in tel["my_brands"]}
    assert by_name["SKT"]["amount"] == 50000 and by_name["SKT"]["rank"] == 1
    assert by_name["KT"]["amount"] == 30000 and by_name["KT"]["rank"] == 2
