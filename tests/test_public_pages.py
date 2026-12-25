# -*- coding: utf-8 -*-
"""v1.1 내부 수정 테스트 — 공개 SSR 페이지·경계·공유 비저장·기간 필터·라이브 가드."""
import copy
import json
import tempfile
from pathlib import Path
from urllib.parse import quote

import pytest

import public_pages
from app import create_app
from cache_store import CacheStore
from mock_data import MockGenRankClient
from snapshot_service import SnapshotService

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def snapshot():
    cache = CacheStore(tempfile.mkdtemp())
    return SnapshotService(MockGenRankClient(week_start="2026-12-20"), cache).get_snapshot()


# ---------- 첫 HTML SSR + SEO ----------

def test_home_first_html_has_ssr_summary_and_seo(client):
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "이번 주 GenRank AI 1위" in html
    assert "스타벅스" in html                      # 스냅샷 기반 SSR(첫 HTML)
    assert 'href="/c/coffee"' in html
    assert "https://www.genrank.com/ko-kr/c/products-food-coffee" in html
    assert 'rel="canonical" href="http://localhost/"' in html
    assert 'property="og:image" content="http://localhost/static/og-image.png"' in html
    assert 'name="description"' in html
    assert "og:title" in html and "twitter:card" in html
    assert "noindex" not in html
    assert "X-Robots-Tag" not in resp.headers
    assert "한눈에" not in html


def test_category_page_ssr_and_links(client):
    resp = client.get("/c/coffee")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "커피 전문점" in html
    assert "스타벅스" in html
    assert "측정 주 2026-12-20" in html
    assert "출처: GenRank.com" in html
    assert "AI 추천 언급 순위이며 품질·판매 순위 아님" in html
    assert 'rel="canonical" href="http://localhost/c/coffee"' in html
    assert 'property="og:image"' in html and "/static/og-image.png" in html
    assert "https://www.genrank.com/ko-kr/c/products-food-coffee" in html
    assert "https://www.genrank.com/ko-kr/e/" + quote("스타벅스", safe="-._~") in html
    assert 'href="/b/' + quote("스타벅스", safe="-._~") + '"' in html
    assert "언급 수 기준" in html
    assert client.get("/c/nope").status_code == 404


def test_brand_page_within_boundary(client):
    # mapper의 내 소비 매칭 slug(starbucks)는 스냅샷의 실제 GenRank slug(스타벅스)로 이어지는 별칭이다.
    resp = client.get("/b/starbucks")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "스타벅스" in html
    assert "https://www.genrank.com/ko-kr/e/" + quote("스타벅스", safe="-._~") in html
    assert 'href="/c/coffee"' in html
    assert 'rel="canonical" href="http://localhost/b/' + quote("스타벅스", safe="-._~") + '"' in html
    assert "og:image" in html
    assert "출처: GenRank.com" in html
    assert client.get("/b/" + quote("스타벅스", safe="-._~")).status_code == 200
    assert client.get("/b/definitely-not-a-brand").status_code == 404


# ---------- 브랜드 페이지 경계(상위 10행 + 매칭 브랜드만) ----------

def test_brand_index_excludes_matrix_only_and_history_only_brands(snapshot):
    snap = copy.deepcopy(snapshot)
    coffee = snap["categories"]["coffee"]
    # 상위 10행 밖(matrix 11~15위)에만 있는 브랜드와 이력에만 있는 브랜드를 추가한다.
    matrix = coffee.setdefault("matrix", {})
    matrix.setdefault("surfaces", [{"model_id": "m1", "name": "표면1"}])
    matrix.setdefault("rows", []).append({
        "rank": 99, "name": "매트릭스전용", "slug": "matrix-only-brand",
        "cells": [{"model_id": "m1", "mentions": 1, "trials": 10}],
    })
    history = coffee.setdefault("history", {})
    history.setdefault("entities", []).append({
        "slug": "history-only-brand", "name": "이력전용",
        "points": [{"week_start": "2026-12-20", "rank": 30}],
    })
    assert public_pages.find_brand(snap, "matrix-only-brand") is None
    assert public_pages.find_brand(snap, "history-only-brand") is None
    idx = public_pages.build_brand_index(snap)
    assert "matrix-only-brand" not in idx and "history-only-brand" not in idx
    # 색인의 모든 항목은 상위 10행(rank 1~10)이거나 매칭 전용 항목(rank None)이다.
    for ent in idx.values():
        for app in ent["appearances"]:
            assert app["rank"] is None or (app["in_top10"] is True and 1 <= app["rank"] <= 10)
    # 상위 10행은 모두 들어 있다.
    top_rows = (snapshot["categories"]["coffee"]["rankings"]["rankings"])[:10]
    for row in top_rows:
        assert public_pages.find_brand(snapshot, row["slug"]) is not None


def test_brand_index_aliases_mapper_slug_to_snapshot_slug(snapshot):
    snap = copy.deepcopy(snapshot)
    rows = snap["categories"]["coffee"]["rankings"]["rankings"]
    for row in rows:
        if row.get("rank") == 1:
            row["slug"] = "스타벅스"     # 실 API처럼 한글 slug
            row["name"] = "스타벅스"
    ent = public_pages.find_brand(snap, "starbucks")   # mapper의 내 소비 매칭 slug
    assert ent is not None and ent["slug"] == "스타벅스"
    assert ent["appearances"][0]["category_id"] == "coffee"
    assert public_pages.find_brand(snap, "스타벅스")["slug"] == "스타벅스"


def test_duplicate_slug_across_categories_merges_appearances(snapshot):
    snap = copy.deepcopy(snapshot)
    # mock의 delivery 1위와 ecommerce 2위 slug를 같은 한글 slug로 바꿔 중복을 만든다.
    for row in snap["categories"]["delivery"]["rankings"]["rankings"]:
        if row.get("rank") == 1:
            row["slug"] = "쿠팡"
            row["name"] = "쿠팡"
    for row in snap["categories"]["ecommerce"]["rankings"]["rankings"]:
        if row.get("rank") == 2:
            row["slug"] = "쿠팡"
            row["name"] = "쿠팡"
    ent = public_pages.find_brand(snap, "쿠팡")
    cats = {a["category_id"] for a in ent["appearances"]}
    assert {"delivery", "ecommerce"} <= cats


# ---------- robots / sitemap / og:image ----------

def test_robots_and_sitemap(client):
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert "text/plain" in robots.headers["Content-Type"]
    text = robots.get_data(as_text=True)
    assert "Allow: /" in text
    assert "Disallow: /" not in text
    assert "Sitemap: http://localhost/sitemap.xml" in text

    site = client.get("/sitemap.xml")
    assert site.status_code == 200
    assert "xml" in site.headers["Content-Type"]
    xml = site.get_data(as_text=True)
    assert "<loc>http://localhost/</loc>" in xml
    assert "<loc>http://localhost/c/coffee</loc>" in xml
    assert "<loc>http://localhost/b/" + quote("스타벅스", safe="-._~") + "</loc>" in xml
    assert "/api/" not in xml
    assert xml.count("<url>") == len(public_pages.sitemap_paths(
        SnapshotService(MockGenRankClient(week_start="2026-12-20"),
                        CacheStore(tempfile.mkdtemp())).get_snapshot()))


def test_og_image_is_1200x630_png():
    raw = (ROOT / "static" / "og-image.png").read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    width = int.from_bytes(raw[16:20], "big")
    height = int.from_bytes(raw[20:24], "big")
    assert (width, height) == (1200, 630)


# ---------- 디자인·문구 ----------

def test_design_cleanup_and_public_links_in_assets():
    css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    assert "linear-gradient" not in css
    assert ".sum-card.accent" not in css and ".summary-grid" not in css
    assert ".chip.neutral" in css
    for word in ("한눈에", "AI 기반", "스마트한", "인사이트"):
        assert word not in js and word not in html and word not in css
    assert "이번 주 격차 요약" in js
    assert "'/c/' + encodeURIComponent(cat.id)" in js
    assert "GENRANK_LANG + '/c/'" in js and "GENRANK_LANG + '/e/'" in js
    assert "'/b/' + encodeURIComponent(slug)" in js
    assert "이어서 할 일" in js
    assert "periodSelect" in js and "periodSelect" in html
    assert "nextSteps" in html and "share-url" in js
    assert "summaryCards" not in js and "summaryCards" not in html
    assert "한눈에" not in (ROOT / "README.md").read_text(encoding="utf-8")


# ---------- 공유 요약: 요약 수치만 URL 토큰, 서버 저장 0 ----------

def test_share_token_contains_only_aggregate_summary(client, demo_items, sample_settings):
    resp = client.post("/api/report", json={"transactions": demo_items, "source": "demo"})
    assert resp.status_code == 200
    report = resp.get_json()
    share = report["share"]
    assert share["path"].startswith("/r/")
    assert "저장되지 않" in share["notice"]

    payload = public_pages.build_share_payload(report)
    dumped = json.dumps(payload, ensure_ascii=False)
    # 입력 원문(가맹점명·거래 id·개별 거래)은 토큰에 들어가지 않는다.
    assert "카페 온도" not in dumped and "교보문고" not in dumped
    assert "demo-001" not in dumped and "transactions" not in dumped
    assert "카페 온도" not in share["path"]
    decoded = public_pages.decode_share_token(share["token"])
    assert decoded["week_start"] == "2026-12-20"
    assert decoded["weighted_expense"] == report["summary"]["weighted_expense"]
    assert decoded["top1_spend"] == report["summary"]["top1_spend"]
    assert len(decoded["categories"]) == 6
    assert all(set(c.keys()) <= {"id", "label", "top1_label", "top1_share_pct",
                                 "my_total", "top1_spend", "category_key"}
               for c in decoded["categories"])

    cache_dir = Path(sample_settings["GENRANK_CACHE_DIR"])
    before = sorted(p.name for p in cache_dir.rglob("*"))
    page = client.get(share["path"])
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "서버에 저장되지 않으며" in html
    assert "출처: GenRank.com" in html
    assert "측정 주 2026-12-20 주" in html
    assert 'rel="canonical"' in html and "og:image" in html
    assert "카페 온도" not in html and "교보문고" not in html
    after = sorted(p.name for p in cache_dir.rglob("*"))
    assert before == after          # 공유 페이지 조회는 아무것도 저장하지 않는다


def test_share_token_invalid_returns_404(client):
    assert client.get("/r/not-a-valid-token").status_code == 404
    assert client.get("/r/" + "A" * 5000).status_code == 404
    assert client.get("/r/abc").status_code == 404


# ---------- 기간 필터 ----------

def test_period_filter_and_labels(client, demo_items):
    week = client.post("/api/report", json={"transactions": demo_items, "period": "week"})
    assert week.status_code == 400
    assert week.get_json()["error"]["code"] == "EMPTY_PERIOD"

    four = client.post("/api/report", json={"transactions": demo_items, "period": "4w"})
    assert four.status_code == 200
    body = four.get_json()
    assert body["period_key"] == "4w"
    assert body["period_label"] == "최근 4주 (2026-11-29~2026-12-26)"
    assert body["period_range"] == {"from": "2026-11-29", "to": "2026-12-26"}
    assert 0 < body["summary"]["expense_count"] < 120
    assert body["summary"]["period"]["from"] >= "2026-11-29"

    txns = [
        {"name": "스타벅스", "amount": 5000, "date": "2026-12-21", "type": "expense"},
        {"name": "스타벅스", "amount": 6000, "date": "2026-12-10", "type": "expense"},
        {"name": "스타벅스", "amount": 7000, "date": "2026-11-01", "type": "expense"},
    ]
    w = client.post("/api/report", json={"transactions": txns, "period": "week"}).get_json()
    assert w["summary"]["expense_count"] == 1 and w["summary"]["total_expense"] == 5000
    assert w["period_label"] == "측정 주 (2026-12-20~2026-12-26)"
    f = client.post("/api/report", json={"transactions": txns, "period": "4w"}).get_json()
    assert f["summary"]["expense_count"] == 2 and f["summary"]["total_expense"] == 11000
    a = client.post("/api/report", json={"transactions": txns, "period": "all"}).get_json()
    assert a["summary"]["expense_count"] == 3 and a["period_label"] == "전체 기간"
    assert a["period_range"] is None
    bad = client.post("/api/report", json={"transactions": txns, "period": "year"})
    assert bad.status_code == 400 and bad.get_json()["error"]["code"] == "INVALID_PERIOD"


# ---------- GENRANK_REQUIRE_LIVE 가드 ----------

def test_require_live_guard_raises_without_key(tmp_path):
    with pytest.raises(RuntimeError) as exc:
        create_app({"GENRANK_REQUIRE_LIVE": "1", "GENRANK_CACHE_DIR": str(tmp_path / "cache")})
    assert "GENRANK_REQUIRE_LIVE" in str(exc.value)
    with pytest.raises(RuntimeError):
        create_app({"GENRANK_REQUIRE_LIVE": "1", "GENRANK_API_KEY": "fake-key-value",
                    "GENRANK_FORCE_SAMPLE": "1", "GENRANK_CACHE_DIR": str(tmp_path / "cache")})


def test_require_live_health_reports_failure_explicitly(tmp_path):
    app = create_app({
        "GENRANK_REQUIRE_LIVE": "1",
        "GENRANK_API_KEY": "fake-key-value-should-not-leak",
        "GENRANK_API_BASE": "http://127.0.0.1:9/api/v2",
        "GENRANK_TIMEOUT": "0.5",
        "GENRANK_CACHE_DIR": str(tmp_path / "cache"),
    })
    app.config.update(TESTING=True)
    c = app.test_client()
    resp = c.get("/api/health")
    assert resp.status_code == 503
    data = resp.get_json()
    assert data["ok"] is False
    assert data["mode"] == "live"
    assert data["require_live"] is True
    assert data["live_ok"] is False
    assert data["error"]["code"] == "LIVE_REQUIRED"
    assert "fake-key-value-should-not-leak" not in json.dumps(data)


def test_sample_health_exposes_reason_and_degraded_flag(client):
    data = client.get("/api/health").get_json()
    assert data["require_live"] is False
    assert data["sample_reason"] in ("missing_api_key", "force_sample")
    assert data["degraded"] is True
    assert data["live_ok"] is False


# ---------- 운영 패키지 ----------

def test_requirements_license_docker_and_readme():
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "gunicorn" in req
    lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert lic.startswith("MIT License") and "서안" in lic
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "gunicorn" in dockerfile and "${PORT:-8000}" in dockerfile
    procfile = (ROOT / "Procfile").read_text(encoding="utf-8")
    assert "gunicorn" in procfile and "$PORT" in procfile
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in ("gunicorn", "GENRANK_REQUIRE_LIVE", "GENRANK_PUBLIC_BASE_URL",
                   "/c/<id>", "/b/<slug>", "/r/<token>", "robots.txt", "sitemap.xml",
                   "og-image", "snapshot_cli.py --refresh", "verify_live.py",
                   "Dockerfile", "Procfile", "시연 영상", "MIT"):
        assert needle in readme, needle
