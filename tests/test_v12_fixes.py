# -*- coding: utf-8 -*-
"""v1.2 개선 테스트 — 데이터 출처 라벨 투명성·산식 안내(/how)·발견 사실·접근성·문서."""
import json
import re
import tempfile
from pathlib import Path

from app import create_app
from report_builder import build_report

ROOT = Path(__file__).resolve().parent.parent


# ---------- 1. 실측/합성 데이터 출처 라벨 ----------

def test_health_exposes_data_origin_for_sample(client):
    data = client.get("/api/health").get_json()
    origin = data["data_origin"]
    assert origin["kind"] == "sample_mock"
    assert "합성" in origin["label"] and "실측 아님" in origin["label"]


def test_health_exposes_live_origin_kind_when_key_present(tmp_path):
    app = create_app({
        "GENRANK_API_KEY": "fake-key-value-should-not-leak",
        "GENRANK_API_BASE": "http://127.0.0.1:9/api/v2",
        "GENRANK_TIMEOUT": "0.3",
        "GENRANK_CACHE_DIR": str(tmp_path / "cache"),
    })
    app.config.update(TESTING=True)
    resp = app.test_client().get("/api/health")
    data = resp.get_json()
    assert data["mode"] == "live"
    assert data["data_origin"]["kind"] == "live_api"
    assert "실측" in data["data_origin"]["label"]
    assert "fake-key-value-should-not-leak" not in json.dumps(data)


def test_report_carries_data_origin_and_discovery_facts(client, demo_items):
    resp = client.post("/api/report", json={"transactions": demo_items, "source": "demo"})
    assert resp.status_code == 200
    report = resp.get_json()
    origin = report["data_origin"]
    assert origin["kind"] == "sample_mock"
    assert origin["week_start"] == "2026-12-20"
    assert origin["built_at"]
    assert origin["stale"] is False
    assert report["sample"] is True

    d = report["discovery"]
    for key in ("outside_top10_spend", "outside_top10_pct", "zero_top1_categories",
                "my_top_outside_top10_categories"):
        assert key in d
    # 카테고리 블록의 상위 10 밖 지출 합 == discovery 값, 분석 지출 범위 안
    outside = sum(c["outside_top10_spend"] for c in report["categories"])
    assert outside == d["outside_top10_spend"]
    assert 0 <= d["outside_top10_spend"] <= report["summary"]["weighted_expense"]
    # 카테고리별 ai_top10_spend + outside_top10_spend == my_total
    for c in report["categories"]:
        assert c["ai_top10_spend"] + c["outside_top10_spend"] == c["my_total"]

    insights = "\n".join(report["insights"])
    assert "AI 종합 순위 상위 10개에 없는 브랜드" in insights
    assert "한 번도 쓰지 않은 카테고리" in insights


def test_live_snapshot_report_marks_live_origin_and_no_sample_notice():
    snap = {
        "language": "ko", "week_start": "2026-12-20", "previous_week": "2026-12-13",
        "built_at": "2026-12-21T01:18:17Z", "sample": False, "origin": "live_api",
        "models": [],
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
        "errors": [],
    }
    txns = [{"name": "스타벅스", "amount": 5000, "date": "2026-12-18"},
            {"name": "메가커피", "amount": 4000, "date": "2026-12-19"}]
    report = build_report(txns, snap)
    assert report["sample"] is False
    assert report["data_origin"]["kind"] == "live_api"
    assert report["data_notice"] == ""
    assert report["data_origin"]["week_start"] == "2026-12-20"


def test_share_token_carries_sample_flag_and_shared_page_shows_banner(client, demo_items):
    report = client.post("/api/report", json={"transactions": demo_items, "source": "demo"}).get_json()
    page = client.get(report["share"]["path"])
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "sample-banner" in html
    assert "합성 샘플 데이터 기준" in html
    assert "실제 GenRank 측정값이 아닙니다" in html


def test_share_token_without_sample_flag_is_not_marked(client):
    import public_pages
    # sample 플래그가 없는 리포트(실측) → 공유 페이지에 샘플 배너가 없다.
    report = {"sample": False, "week_start": "2026-12-20",
              "summary": {"total_expense": 1000, "weighted_expense": 1000, "top1_spend": 100,
                          "top1_alignment_pct": 10, "top3_alignment_pct": 20, "gap_label": "격차 큼",
                          "gap_level": "high", "categories_analyzed": 1, "gap_category_count": 1,
                          "expense_count": 1, "period": {"from": "2026-12-18", "to": "2026-12-18"}},
              "categories": [], "period_label": "전체 기간"}
    token = public_pages.share_info(report)["token"]
    assert public_pages.decode_share_token(token)["sample"] is False
    page = client.get("/r/" + token)
    assert page.status_code == 200
    assert "sample-banner" not in page.get_data(as_text=True)


def test_sample_flag_banner_on_home_and_public_pages(client):
    for path in ("/", "/c/coffee", "/b/starbucks", "/how"):
        html = client.get(path).get_data(as_text=True)
        assert "sample-flag" in html, path
        assert "합성 샘플 데이터" in html, path


# ---------- 2. 산식·출처 안내(/how) ----------

def test_how_page_ssr_and_seo(client):
    resp = client.get("/how")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "산식·출처 안내" in html
    assert 'rel="canonical" href="http://localhost/how"' in html
    assert 'property="og:image"' in html
    assert 'name="description"' in html
    assert "noindex" not in html
    assert "출처: GenRank.com" in html
    assert "AI 추천 언급 순위이며 품질·판매 순위 아님" in html
    # 공식
    assert "top1_spend" in html and "weighted_expense" in html
    assert "15%" in html and "35%" in html
    assert "rank == 1" in html or "rank == 1" in html.replace("&lt;", "<")
    assert "언급 수 기준" in html
    # 6개 카테고리 key·GenRank 원문 링크
    for key in ("products-food-coffee", "services-food", "software-ecommerce",
                "products-fashion", "software-entertainment-videostreaming", "services-telecom"):
        assert key in html
    # 사이트맵·홈·푸터 연결
    sitemap = client.get("/sitemap.xml").get_data(as_text=True)
    assert "<loc>http://localhost/how</loc>" in sitemap
    home = client.get("/").get_data(as_text=True)
    assert 'href="/how"' in home


def test_how_page_has_no_banned_empty_words(client):
    html = client.get("/how").get_data(as_text=True)
    for word in ("한눈에", "AI 기반", "스마트한", "인사이트"):
        assert word not in html


def test_how_page_handles_no_snapshot(tmp_path):
    app = create_app({"GENRANK_FORCE_SAMPLE": "1", "GENRANK_SAMPLE_WEEK_START": "2026-12-20",
                      "GENRANK_CACHE_DIR": str(tmp_path / "cache")})
    app.config.update(TESTING=True)
    resp = app.test_client().get("/how")
    assert resp.status_code == 200
    assert "산식·출처 안내" in resp.get_data(as_text=True)


# ---------- 3. 사용자 가치 요약·접근성 마크업 ----------

def test_index_has_value_summary_origin_note_noscript_and_focusable_report_title():
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    assert 'class="value-list"' in html
    assert "이 리포트에서 보는 것" in html
    assert 'id="originNote"' in html
    assert '<noscript>' in html
    assert 'id="reportTitle"' in html and 'tabindex="-1"' in html
    assert 'aria-busy' not in html  # 속성은 JS가 상태에 따라 붙인다
    assert "setAttribute('aria-busy'" in (ROOT / "static" / "app.js").read_text(encoding="utf-8")


def test_js_moves_focus_and_respects_reduced_motion():
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert "titleEl.focus" in js
    assert "prefers-reduced-motion" in js
    assert "data_origin" in js
    assert "originNote" in js
    assert "aria-busy" in js
    assert "href: '/how'" in js


def test_muted_color_contrast_meets_wcag_aa():
    css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    m = re.search(r"--muted:\s*(#[0-9a-fA-F]{6})", css)
    assert m, "muted color token missing"
    assert m.group(1).lower() != "#67717f"      # 4.46:1 (AA 미달)이었던 색
    assert "#67717f" not in css

    def lum(hexcolor):
        h = hexcolor.lstrip("#")
        vals = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        r, g, b = (f(v) for v in vals)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    def ratio(a, b):
        la, lb = sorted([lum(a), lum(b)], reverse=True)
        return (la + 0.05) / (lb + 0.05)

    for bg in ("#f4f3ef", "#ffffff", "#f0f1f3", "#e7eaee"):
        assert ratio(m.group(1), bg) >= 4.5, (m.group(1), bg)


# ---------- 4. 문서 ----------

def test_readme_documents_v12_changes():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in ("/how", "데이터 출처", "data_origin", "실측", "합성", "demo-video-script-v12.md"):
        assert needle in readme, needle
    assert "test_v12_fixes.py" in readme
