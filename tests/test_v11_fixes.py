# -*- coding: utf-8 -*-
"""v1.1 F-1~F-5 결함 수정 회귀 테스트 (2026-12-25).

F-1 데모 '측정 주' 선택 시 400 EMPTY_PERIOD → UI 비활성화·fallback용 안내 필드
F-2 /og-image.png 별칭 200
F-3 sticky .topbar 아래 앵커 이동 가림 → scroll-padding-top
F-4 JS 순위표 .table-wrap 래퍼
F-5 샘플 mock 영문 slug → 실제 GenRank(ko-kr) slug
"""
import re
import tempfile
from pathlib import Path
from urllib.parse import quote

import pytest

import public_pages
from cache_store import CacheStore
from mock_data import CATALOG, MockGenRankClient
from snapshot_service import SnapshotService

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def snapshot():
    cache = CacheStore(tempfile.mkdtemp())
    return SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache).get_snapshot()


# ---------- F-1: 기간 필터 안내 필드 · UI 비활성화/fallback ----------

def test_empty_period_error_carries_guidance_fields(client, demo_items):
    resp = client.post("/api/report", json={"transactions": demo_items, "period": "week"})
    assert resp.status_code == 400
    err = resp.get_json()["error"]
    assert err["code"] == "EMPTY_PERIOD"
    assert err["period"] == "week"
    assert "측정 주" in err["period_label"]
    assert err["period_range"] == {"from": "2026-12-20", "to": "2026-12-26"}
    assert err["suggested_period"] == "all"
    counts = err["period_counts"]
    assert counts["all"] == 120
    assert counts["week"] == 0
    assert 0 < counts["4w"] < 120


def test_report_response_includes_period_counts(client, demo_items):
    all_body = client.post("/api/report", json={"transactions": demo_items, "period": "all"}).get_json()
    counts = all_body["period_counts"]
    assert set(counts.keys()) == {"all", "4w", "week"}
    assert counts["all"] == 120 and counts["week"] == 0

    four = client.post("/api/report", json={"transactions": demo_items, "period": "4w"}).get_json()
    assert four["period_counts"] == counts
    assert four["summary"]["expense_count"] == counts["4w"]   # 데모는 전부 지출 거래

    txns = [
        {"name": "스타벅스", "amount": 5000, "date": "2026-12-21", "type": "expense"},
        {"name": "스타벅스", "amount": 6000, "date": "2026-12-10", "type": "expense"},
        {"name": "스타벅스", "amount": 7000, "date": "2026-11-01", "type": "expense"},
    ]
    week = client.post("/api/report", json={"transactions": txns, "period": "week"})
    assert week.status_code == 200
    body = week.get_json()
    assert body["period_counts"] == {"all": 3, "4w": 2, "week": 1}


def test_period_counts_helper_matches_filter_lengths(demo_items):
    from app import _filter_period, _period_counts
    txns = [
        {"name": "a", "amount": 1, "date": "2026-12-20", "type": "expense"},
        {"name": "b", "amount": 1, "date": "2026-12-27", "type": "expense"},   # 측정 주 밖
        {"name": "c", "amount": 1, "date": "2026-11-29", "type": "expense"},   # 4주 경계 포함
        {"name": "d", "amount": 1, "type": "expense"},                          # 날짜 없음 → all만
    ]
    counts = _period_counts(txns, "2026-12-20")
    assert counts == {"all": 4, "4w": 2, "week": 1}
    for key, n in counts.items():
        assert len(_filter_period(txns, "2026-12-20", key)) == n
    # 날짜 없는 거래만 있으면 week·4w는 0 → UI가 비활성화한다.
    assert _period_counts([{"name": "x", "amount": 1, "type": "expense"}], "2026-12-20") == {
        "all": 1, "4w": 0, "week": 0}


def test_frontend_disables_empty_periods_and_falls_back_without_error():
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    assert "function periodRange(" in js and "function periodCountsFor(" in js
    assert "function updatePeriodOptions(" in js and "updatePeriodOptions(report.week_start)" in js
    assert "opt.disabled = n === 0" in js and "(거래 없음)" in js
    assert "err.code === 'EMPTY_PERIOD'" in js and "err.suggested_period" in js
    assert "addBanner('info'" in js and "fallbackNotice" in js
    assert "chosen.disabled" in js
    assert ".banner.info" in css
    assert 'id="periodSelect"' in html
    assert "periodNote" in html


# ---------- F-2: /og-image.png 별칭 200 ----------

def test_og_image_alias_route_returns_png(client):
    static_raw = (ROOT / "static" / "og-image.png").read_bytes()
    resp = client.get("/og-image.png")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"] == "image/png"
    assert resp.data == static_raw
    assert resp.data[:8] == b"\x89PNG\r\n\x1a\n"
    assert int.from_bytes(resp.data[16:20], "big") == 1200
    assert int.from_bytes(resp.data[20:24], "big") == 630
    assert client.get("/static/og-image.png").status_code == 200
    assert client.get("/og-image.png", query_string={"v": "1"}).status_code == 200


def test_og_image_meta_still_points_to_static_path(client):
    html = client.get("/").get_data(as_text=True)
    assert 'property="og:image" content="http://localhost/static/og-image.png"' in html


# ---------- F-3: sticky topbar 아래 앵커 가림 ----------

def test_css_scroll_padding_accounts_for_sticky_topbar():
    css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    html_rule = re.search(r"\bhtml\s*\{([^}]*)\}", css)
    assert html_rule is not None
    m = re.search(r"scroll-padding-top:\s*(\d+)px", html_rule.group(1))
    assert m is not None, "html 규칙에 scroll-padding-top이 있어야 한다"
    assert int(m.group(1)) >= 60          # topbar 실측 60px 이상
    assert re.search(r"\.topbar\s*\{[^}]*position:\s*sticky", css)
    # 모든 공개 페이지가 같은 CSS를 쓴다(자식 템플릿은 public_base.html을 상속).
    base = (ROOT / "templates" / "public_base.html").read_text(encoding="utf-8")
    assert "styles.css" in base
    for name in ("category.html", "brand.html", "shared.html", "not_found.html"):
        assert 'extends "public_base.html"' in (ROOT / "templates" / name).read_text(encoding="utf-8")
    assert "styles.css" in (ROOT / "templates" / "index.html").read_text(encoding="utf-8")


# ---------- F-4: JS 순위표 .table-wrap ----------

def test_js_ranking_table_is_wrapped_in_table_wrap():
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    wrap = js.find("el('div', { class: 'table-wrap' }")
    table = js.find("el('table', { class: 'rank-table' }", wrap)
    assert wrap > 0 and table > wrap
    assert table - wrap < 160             # 바로 감싼다
    assert ".table-wrap { overflow-x: auto; }" in (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    for name in ("category.html", "brand.html", "shared.html"):
        assert 'class="table-wrap"' in (ROOT / "templates" / name).read_text(encoding="utf-8")


# ---------- F-5: 샘플 mock slug = 실제 GenRank(ko-kr) slug ----------

EXPECTED_MOCK_SLUGS = {
    "coffee": {
        "스타벅스": "스타벅스", "메가커피": "메가커피", "컴포즈커피": "컴포즈커피",
        "투썸플레이스": "투썸", "이디야커피": "이디야", "커피빈": "커피빈-카페-체인",
    },
    "delivery": {
        "배달의민족": "배달의민족", "쿠팡이츠": "쿠팡이츠", "요기요": "요기요",
        "땡겨요": "땡겨요", "위메프오": "위메프오", "배달특급": "배달특급",
    },
    "ecommerce": {
        "쿠팡": "쿠팡", "네이버쇼핑": "네이버-쇼핑", "무신사": "무신사",
        "11번가": "11번가", "G마켓": "g마켓", "스마트스토어": "스마트스토어",
    },
    "fashion": {
        "유니클로": "유니클로", "무신사 스탠다드": "무신사-스탠다드", "Cartier": "cartier-2",
        "SPAO": "spao", "노스페이스": "노스페이스", "안다르": "안다르", "나이키": "나이키",
        "젝시믹스": "젝시믹스", "리바이스": "리바이스", "탑텐": "탑텐",
    },
    "ott": {
        "넷플릭스": "넷플릭스", "TVING": "tving", "쿠팡플레이": "쿠팡플레이",
        "디즈니+": "디즈니", "Wavve": "wavve", "왓챠": "왓챠",
    },
    "telecom": {
        "SKT": "sk텔레콤", "KT": "kt", "LG U+": "lg-u", "알뜰폰": "알뜰폰",
    },
}


def test_mock_catalog_slugs_are_real_genrank_slugs():
    for cid, expected in EXPECTED_MOCK_SLUGS.items():
        got = {b["name"]: b["slug"] for b in CATALOG[cid]["brands"]}
        assert got == expected, cid
    # 영문 임의 slug(다른 엔티티/404로 가던 값)는 남아 있지 않다.
    legacy = {"starbucks", "mega-coffee", "compose-coffee", "twosome-place", "ediya-coffee",
              "coffee-bean", "baemin", "coupang-eats", "yogiyo", "ttaenggyeoyo", "wemake-price",
              "baedal-teukgeup", "coupang", "naver-shopping", "musinsa", "11st", "gmarket",
              "smartstore", "uniqlo", "musinsa-standard", "cartier", "the-north-face", "andar",
              "nike", "xexymix", "levis", "topten", "netflix", "disney-plus", "coupang-play",
              "skt", "lgu-plus", "mvno"}
    all_slugs = {b["slug"] for c in CATALOG.values() for b in c["brands"]}
    assert not (all_slugs & legacy)


def test_mock_snapshot_slugs_consistent_across_rankings_matrix_history(snapshot):
    for cid, cat in snapshot["categories"].items():
        rows = cat["rankings"]["rankings"]
        row_slugs = {r["slug"] for r in rows}
        assert row_slugs == set(EXPECTED_MOCK_SLUGS[cid].values())
        hist = {e["slug"] for e in (cat.get("history") or {}).get("entities") or []}
        assert hist == row_slugs
        matrix = cat.get("matrix") or {}
        mrows = {r["slug"] for r in matrix.get("rows") or []}
        assert mrows <= row_slugs


def test_sample_pages_link_real_ko_slug_and_alias_still_resolves(client):
    st = quote("스타벅스", safe="-._~")
    cat_html = client.get("/c/coffee").get_data(as_text=True)
    assert "https://www.genrank.com/ko-kr/e/" + st in cat_html
    assert "https://www.genrank.com/ko-kr/e/starbucks" not in cat_html
    alias = client.get("/b/starbucks")
    assert alias.status_code == 200
    body = alias.get_data(as_text=True)
    assert "https://www.genrank.com/ko-kr/e/" + st in body
    assert 'rel="canonical" href="http://localhost/b/' + st + '"' in body
    assert client.get("/b/" + st).status_code == 200
    # 투썸플레이스 mock 행은 실제 GenRank 엔티티 slug '투썸'으로 링크된다.
    assert "https://www.genrank.com/ko-kr/e/" + quote("투썸", safe="-._~") in cat_html
    assert client.get("/b/" + quote("투썸", safe="-._~")).status_code == 200


def test_mapper_brands_have_real_genrank_slug():
    from mapper import CATEGORY_RULES
    real_ascii_slugs = {"spao", "tving", "wavve", "kt", "cartier-2", "lg-u"}   # 2026-12-25 실측으로 확인한 실제 영문 slug
    for rule in CATEGORY_RULES:
        for b in rule["brands"]:
            gs = b.get("genrank_slug")
            assert gs, (rule["id"], b["slug"])
            # 영문 임의 slug를 그대로 쓰는 브랜드는 실제 영문 slug로 확인된 것뿐이다.
            if re.fullmatch(r"[a-z0-9-]+", gs):
                assert gs in real_ascii_slugs, (b["slug"], gs)
            assert gs != b["slug"] or gs in real_ascii_slugs


def test_report_ranking_slug_falls_back_to_real_genrank_slug_outside_top10(snapshot):
    """실 스냅샷처럼 상위 10행에 없는 내 소비 브랜드도 실제 ko-kr slug로 GenRank 링크를 만든다."""
    import copy
    from report_builder import build_report
    snap = copy.deepcopy(snapshot)
    rows = snap["categories"]["ecommerce"]["rankings"]["rankings"]
    snap["categories"]["ecommerce"]["rankings"]["rankings"] = [
        r for r in rows if r["name"] not in ("네이버쇼핑", "G마켓")]
    txns = [
        {"name": "네이버쇼핑", "amount": 30000, "date": "2026-12-10", "type": "expense"},
        {"name": "G마켓", "amount": 20000, "date": "2026-12-10", "type": "expense"},
        {"name": "쿠팡", "amount": 10000, "date": "2026-12-10", "type": "expense"},
    ]
    report = build_report(txns, snap)
    ecom = next(c for c in report["categories"] if c["id"] == "ecommerce")
    by_name = {b["name"]: b for b in ecom["my_brands"]}
    assert by_name["네이버쇼핑"]["in_ranking"] is False
    assert by_name["네이버쇼핑"]["ranking_slug"] == "네이버-쇼핑"
    assert by_name["G마켓"]["ranking_slug"] == "g마켓"
    assert by_name["쿠팡"]["ranking_slug"] == "쿠팡"     # 상위 10행 행 slug 우선


def test_matched_only_brand_page_uses_real_genrank_url(client):
    # 유튜브 프리미엄은 mock 순위 6개 행에는 없고 mapper에만 있는 브랜드(매칭 전용)다.
    resp = client.get("/b/youtube-premium")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "이번 주 6개 카테고리 상위 10개 행에는 아직 없습니다" in html
    assert "https://www.genrank.com/ko-kr/e/" + quote("유튜브-프리미엄", safe="-._~") in html
    assert "/e/youtube-premium" not in html
