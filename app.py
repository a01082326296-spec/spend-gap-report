# -*- coding: utf-8 -*-
"""소비 격차 리포트 — AI가 고른 1위, 나는 어디에 썼나 (GenRank 2027 개발 트랙 프로토타입).

Flask 서버:
- `/`                     메인 화면(첫 HTML에 이번 주 AI 1위 SSR 블록 포함)
- `/c/<id>`               카테고리 주간 순위 서버 렌더 페이지
- `/b/<slug>`             브랜드 페이지(6개 카테고리 상위 10개 행 + 내 소비 매칭 브랜드만)
- `/r/<token>`            공유 요약(집계 수치만 URL 토큰, 서버 저장 없음)
- `/robots.txt`, `/sitemap.xml`
- `/api/demo`             합성 데모 120건
- `/api/parse`            소비 CSV·TSV·문자 파서 (요청 안에서만 처리, 저장 없음)
- `/api/report`           소비 내역 × GenRank.com API v2 주간 스냅샷 → 격차 리포트
- `/api/snapshot`         주간 스냅샷 상태·갱신
- `/api/health`           모드(실 API / 샘플)와 측정 주

GenRank API 키는 환경변수 GENRANK_API_KEY로만 읽는다. 브라우저에는 절대 내려보내지 않는다.
GENRANK_REQUIRE_LIVE=1 이면 키가 없거나 샘플 모드일 때 조용히 샘플로 뜨지 않고 기동을 중단한다.
"""
from __future__ import annotations

import json
import os
import time
from datetime import date, timedelta
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request, send_from_directory

import parser as spend_parser
import public_pages
from cache_store import CacheStore
from genrank_client import GenRankClient, GenRankError
from mapper import CATEGORY_RULES, RULE_BY_ID
from mock_data import MockGenRankClient
from report_builder import (FIXED_NOTICE, ATTRIBUTION, ValidationError, build_report,
                            sanitize_transactions, GAP_HIGH_PCT, GAP_MEDIUM_PCT, CATEGORY_GAP_PCT)
from snapshot_service import (SnapshotService, SnapshotUnavailable,
                              load_category_key_overrides, parse_category_ids)

BASE_DIR = Path(__file__).resolve().parent
PERIOD_KEYS = ("all", "week", "4w")
SNAPSHOT_FAIL_TTL = 30.0

HOME_TITLE = "소비 격차 리포트 — AI가 고른 1위, 나는 어디에 썼나"
HOME_DESCRIPTION = ("내 소비 내역을 GenRank.com의 주간 AI 추천 순위에 비추어, "
                    "AI 6곳이 꼽은 1위 브랜드와 내 지출의 격차를 보여 주는 리포트.")


def _load_dotenv(path: Path) -> None:
    """python-dotenv 없이 .env 한 파일만 읽는다(이미 있는 환경변수는 덮지 않음)."""
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def _demo_items() -> tuple[list[dict], dict]:
    path = BASE_DIR / "data" / "demo_transactions.json"
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    items = data.get("items") or []
    meta = data.get("meta") or {}
    return items, meta


def _period_range(week_start: str | None, period: str):
    if period not in ("week", "4w") or not week_start:
        return None
    try:
        w = date.fromisoformat(str(week_start)[:10])
    except ValueError:
        return None
    if period == "week":
        return w, w + timedelta(days=6)
    return w - timedelta(days=21), w + timedelta(days=6)


def _period_label(week_start: str | None, period: str) -> str:
    rng = _period_range(week_start, period)
    if rng is None:
        return "전체 기간"
    start, end = rng
    name = "측정 주" if period == "week" else "최근 4주"
    return "%s (%s~%s)" % (name, start.isoformat(), end.isoformat())


def _filter_period(transactions: list[dict], week_start: str | None, period: str) -> list[dict]:
    rng = _period_range(week_start, period)
    if rng is None:
        return transactions
    start_s, end_s = rng[0].isoformat(), rng[1].isoformat()
    out = []
    for t in transactions:
        d = t.get("date") or ""
        if len(d) == 10 and start_s <= d <= end_s:
            out.append(t)
    return out


def _period_counts(transactions: list[dict], week_start: str | None) -> dict:
    """기간 선택지별 거래 건수 — UI가 거래 없는 기간을 비활성화/안내하는 데 쓴다."""
    return {key: len(_filter_period(transactions, week_start, key)) for key in PERIOD_KEYS}


def _won_filter(value) -> str:
    try:
        return format(int(round(float(value))), ",") + "원"
    except (TypeError, ValueError):
        return str(value)


def create_app(settings: dict | None = None) -> Flask:
    _load_dotenv(BASE_DIR / ".env")
    overrides = dict(settings or {})

    def cfg(name: str, default: str = "") -> str:
        if name in overrides and overrides[name] is not None:
            return str(overrides[name])
        return os.environ.get(name, default)

    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 업로드 2MB 제한
    app.config["JSON_AS_ASCII"] = False

    api_key = cfg("GENRANK_API_KEY", "").strip()
    base_url = cfg("GENRANK_API_BASE", "https://www.genrank.com/api/v2")
    language = cfg("GENRANK_LANGUAGE", "ko") or "ko"
    cache_dir = cfg("GENRANK_CACHE_DIR", str(BASE_DIR / "cache"))
    timeout = float(cfg("GENRANK_TIMEOUT", "15") or 15)
    force_sample = cfg("GENRANK_FORCE_SAMPLE", "").lower() in ("1", "true", "yes")
    require_live = cfg("GENRANK_REQUIRE_LIVE", "").lower() in ("1", "true", "yes")
    public_base_url = cfg("GENRANK_PUBLIC_BASE_URL", "").strip()
    key_overrides = load_category_key_overrides(cfg("GENRANK_CATEGORY_KEYS", ""))
    category_ids = parse_category_ids(cfg("GENRANK_SNAPSHOT_CATEGORIES", ""), key_overrides)

    if require_live and (not api_key or force_sample):
        reason = "GENRANK_FORCE_SAMPLE이 켜져" if force_sample else "GENRANK_API_KEY가 비어"
        raise RuntimeError(
            "GENRANK_REQUIRE_LIVE=1 이지만 %s 있어 실 API 모드로 시작할 수 없습니다. "
            "샘플 모드로 대체하지 않았습니다. 키를 설정하거나 GENRANK_REQUIRE_LIVE를 끄세요." % reason
        )

    cache = CacheStore(cache_dir)
    use_sample = (not api_key) or force_sample
    if use_sample:
        week_override = cfg("GENRANK_SAMPLE_WEEK_START", "").strip() or None
        client = MockGenRankClient(week_start=week_override)
    else:
        client = GenRankClient(api_key=api_key, base_url=base_url, language=language,
                               cache=cache, timeout=timeout)

    service = SnapshotService(client, cache, language=language, category_ids=category_ids,
                              category_key_overrides=key_overrides)
    state = {
        "client": client, "cache": cache, "service": service, "sample": use_sample,
        "language": language, "category_ids": category_ids,
        "_snap_fail": {"at": 0.0, "error": None},
    }
    app.extensions["genrank"] = state

    app.jinja_env.filters["won"] = _won_filter
    app.jinja_env.globals["genrank_category_url"] = lambda key: public_pages.genrank_category_url(key, language)
    app.jinja_env.globals["genrank_brand_url"] = lambda slug: public_pages.genrank_brand_url(slug, language)

    def api_error(status: int, code: str, message: str, **extra):
        payload = {"ok": False, "error": {"status": status, "code": code, "message": message}}
        payload["error"].update({k: v for k, v in extra.items() if v is not None})
        return jsonify(payload), status

    def _public_base() -> str:
        if public_base_url:
            return public_base_url.rstrip("/")
        return request.url_root.rstrip("/")

    def _public_url(path: str) -> str:
        if not path.startswith("/"):
            path = "/" + path
        return _public_base() + path

    def _og_image_url() -> str:
        return _public_url("/static/og-image.png")

    def _page_ctx(**extra) -> dict:
        ctx = {
            "page_title": HOME_TITLE,
            "page_description": HOME_DESCRIPTION,
            "canonical": _public_url(request.path),
            "og_image": _og_image_url(),
            "week_start": None,
            "sample": use_sample,
        }
        ctx.update(extra)
        return ctx

    def _try_snapshot():
        """캐시된 스냅샷을 우선 쓰고, 없으면 한 번 받아 본다. 실패는 30초간 기억한다."""
        try:
            snap = service.peek_snapshot()
        except Exception:  # peek은 실패해도 None을 돌려주지만 방어
            snap = None
        if snap:
            return snap, None
        fail = state["_snap_fail"]
        now = time.time()
        if fail["error"] is not None and now - fail["at"] < SNAPSHOT_FAIL_TTL:
            return None, fail["error"]
        try:
            snap = service.get_snapshot()
            fail["at"], fail["error"] = 0.0, None
            return snap, None
        except SnapshotUnavailable as exc:
            err = {"code": exc.code, "message": exc.message, "retry_after": exc.retry_after}
            fail["at"], fail["error"] = now, err
            return None, err

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---------- 화면 ----------
    @app.get("/")
    def index():
        snap, _err = _try_snapshot()
        ssr = public_pages.build_home_ssr(snap, language)
        return render_template(
            "index.html", attribution=ATTRIBUTION, fixed_notice=FIXED_NOTICE,
            ssr=ssr, require_live=require_live,
            **_page_ctx(canonical=_public_url("/"), week_start=(snap or {}).get("week_start"))
        )

    @app.get("/c/<cid>")
    def category_page(cid):
        snap, err = _try_snapshot()
        if not snap:
            return render_template(
                "public_error.html",
                message=(err or {}).get("message") or "주간 스냅샷을 불러오지 못했습니다.",
                categories=[], **_page_ctx(page_title="카테고리 순위를 불러오지 못했습니다 | 소비 격차 리포트")
            ), 503
        views = public_pages.build_category_views(snap, language)
        view = next((v for v in views if v["id"] == cid), None)
        if view is None:
            return _render_not_found(snap)
        other = [v for v in views if v["id"] != cid]
        top1 = view["top1_label"] or "표시할 1위 없음"
        title = "%s — 이번 주 AI 추천 1위 %s | 소비 격차 리포트" % (view["label"], top1)
        desc = ("%s 이번 주 GenRank AI 추천 1위는 %s(측정 주 %s). 상위 %d개 브랜드와 AI 서비스별 1위, "
                "출처: GenRank.com." % (view["label"], top1, view["week_start"], len(view["rankings"])))
        return render_template(
            "category.html", category=view, other_categories=other,
            **_page_ctx(page_title=title, page_description=desc,
                        canonical=_public_url("/c/" + view["id"]), week_start=view["week_start"])
        )

    @app.get("/b/<slug>")
    def brand_page(slug):
        snap, err = _try_snapshot()
        if not snap:
            return render_template(
                "public_error.html",
                message=(err or {}).get("message") or "주간 스냅샷을 불러오지 못했습니다.",
                categories=[], **_page_ctx(page_title="브랜드 순위를 불러오지 못했습니다 | 소비 격차 리포트")
            ), 503
        brand = public_pages.find_brand(snap, slug, language)
        if brand is None:
            return _render_not_found(snap)
        views = public_pages.build_category_views(snap, language)
        first = brand["appearances"][0]
        if first["rank"]:
            title = "%s — %s AI 추천 %d위 | 소비 격차 리포트" % (
                brand["name"], first["category_label"], first["rank"])
            desc = ("%s가 GenRank %s 이번 주 AI 추천 순위 %d위(측정 주 %s)에 올랐습니다. "
                    "출처: GenRank.com." % (brand["name"], first["category_label"], first["rank"],
                                            first["week_start"]))
        else:
            title = "%s — 내 소비 매칭 브랜드 | 소비 격차 리포트" % brand["name"]
            desc = ("%s는 이 서비스의 소비 매칭 규칙에 등록된 브랜드입니다. 이번 주 %s 상위 10위 밖입니다. "
                    "출처: GenRank.com." % (brand["name"], first["category_label"]))
        return render_template(
            "brand.html", brand=brand, other_categories=views,
            **_page_ctx(page_title=title, page_description=desc,
                        canonical=_public_url("/b/" + public_pages.quote_slug(brand["slug"])),
                        week_start=first["week_start"])
        )

    @app.get("/r/<token>")
    def shared_report(token):
        data = public_pages.decode_share_token(token)
        if data is None:
            return _render_not_found()
        title = "내 소비 격차 요약 — AI 1위 브랜드에 쓴 돈 %d%% | 소비 격차 리포트" % data["top1_alignment_pct"]
        desc = ("분석 지출 %s 중 AI 1위 브랜드에 쓴 돈 %s(%d%%). 측정 주 %s. 집계 요약 수치만 링크에 담긴 공유 페이지입니다. "
                "출처: GenRank.com." % (format(data["weighted_expense"], ","),
                                        format(data["top1_spend"], ","), data["top1_alignment_pct"],
                                        data["week_start"] or "-"))
        return render_template(
            "shared.html", data=data, share_notice=public_pages.SHARE_NOTICE,
            **_page_ctx(page_title=title, page_description=desc,
                        canonical=_public_url("/r/" + token), week_start=data["week_start"])
        )

    # ---------- 산식·출처 안내 ----------
    @app.get("/how")
    def methodology_page():
        snap, _err = _try_snapshot()
        snap_cats = (snap or {}).get("categories") or {}
        categories = []
        for rule in CATEGORY_RULES:
            cid = rule["id"]
            # 표에는 지금 런타임에 실제로 쓰는 key를 보여 준다:
            # GENRANK_CATEGORY_KEYS override → 스냅샷이 확정한 key → 규칙 기본 key 순.
            key = (key_overrides.get(cid)
                   or (snap_cats.get(cid) or {}).get("key")
                   or rule.get("key") or "")
            categories.append({
                "id": cid, "label": rule["label"], "key": key,
                "internal_url": "/c/" + cid,
            })
        return render_template(
            "methodology.html", categories=categories,
            methodology_version=next((c.get("methodology_version") for c in snap_cats.values()
                                      if c.get("methodology_version")), "") or "",
            gap_thresholds={"high": GAP_HIGH_PCT, "medium": GAP_MEDIUM_PCT,
                            "category": CATEGORY_GAP_PCT},
            **_page_ctx(
                page_title="산식·출처 안내 — 점수·순위·격차를 계산하는 방법 | 소비 격차 리포트",
                page_description="GenRank.com 주간 AI 추천 순위의 점수·순위와 내 소비 격차(정렬도·격차 등급)를 어떤 공식과 데이터로 계산하는지, 기간·매칭 규칙과 한계까지 설명합니다. 출처: GenRank.com.",
                canonical=_public_url("/how"),
                week_start=(snap or {}).get("week_start"),
            )
        )

    # ---------- 검색 노출 ----------
    @app.get("/og-image.png")
    def og_image_alias():
        """OG 이미지 별칭 경로 — 메타의 /static/og-image.png와 같은 파일을 200으로 돌려준다."""
        return send_from_directory(app.static_folder, "og-image.png", mimetype="image/png")

    @app.get("/robots.txt")
    def robots_txt():
        body = "User-agent: *\nAllow: /\n\nSitemap: %s\n" % _public_url("/sitemap.xml")
        return Response(body, mimetype="text/plain")

    @app.get("/sitemap.xml")
    def sitemap_xml():
        snap, _err = _try_snapshot()
        body = public_pages.build_sitemap_xml(_public_base(), snap, language)
        return Response(body, mimetype="application/xml; charset=utf-8")

    # ---------- 상태 ----------
    @app.get("/api/health")
    def api_health():
        out = {
            "ok": True,
            "mode": "sample" if use_sample else "live",
            "sample": use_sample,
            "data_origin": {
                "kind": "sample_mock" if use_sample else "live_api",
                "label": ("합성 샘플 데이터(실측 아님)" if use_sample else "GenRank API v2 실측 스냅샷"),
            },
            "has_api_key": bool(api_key) and not force_sample,
            "require_live": require_live,
            "language": language,
            "category_ids": category_ids,
            "attribution": dict(ATTRIBUTION),
            "fixed_notice": FIXED_NOTICE,
            "week_start": None,
            "snapshot_built_at": None,
            "snapshot_ready": False,
            "sample_note": None,
            "sample_reason": (("force_sample" if force_sample else "missing_api_key")
                              if use_sample else None),
            "degraded": bool(use_sample),
            "live_ok": False,
        }
        try:
            week = service.latest_week()
            out["week_start"] = week
            snap = service.peek_snapshot()
            if snap:
                out["snapshot_ready"] = True
                out["snapshot_built_at"] = snap.get("built_at")
                out["week_start"] = snap.get("week_start") or week
                out["snapshot_categories"] = list((snap.get("categories") or {}).keys())
                out["stale"] = bool(snap.get("stale"))
                out["data_origin"]["week_start"] = snap.get("week_start")
                out["data_origin"]["built_at"] = snap.get("built_at")
                out["data_origin"]["snapshot_origin"] = snap.get("origin") or ("sample_mock" if snap.get("sample") else "live_api")
        except SnapshotUnavailable as exc:
            out["week_start_error"] = {"code": exc.code, "message": exc.message,
                                       "retry_after": exc.retry_after}
        if use_sample:
            from mock_data import SAMPLE_NOTICE
            out["sample_note"] = SAMPLE_NOTICE
        out["live_ok"] = bool(
            (not use_sample) and out.get("snapshot_ready") and not out.get("stale")
            and not out.get("week_start_error")
        )
        if require_live and not out["live_ok"]:
            out["ok"] = False
            out["error"] = {"status": 503, "code": "LIVE_REQUIRED",
                            "message": "GENRANK_REQUIRE_LIVE=1 이지만 실 API 스냅샷이 준비되지 않았습니다."}
            return jsonify(out), 503
        return jsonify(out)

    # ---------- 데모 · 템플릿 ----------
    @app.get("/api/demo")
    def api_demo():
        items, meta = _demo_items()
        return jsonify({"ok": True, "items": items, "meta": meta})

    @app.get("/api/sample-csv")
    def api_sample_csv():
        return Response(
            spend_parser.CSV_TEMPLATE,
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="spend-gap-template.csv"'},
        )

    # ---------- 파서 ----------
    @app.post("/api/parse")
    def api_parse():
        items, info = [], {}
        try:
            if "file" in request.files and request.files["file"].filename:
                f = request.files["file"]
                data = f.read()
                if not data:
                    return api_error(400, "EMPTY_FILE", "빈 파일입니다.")
                items, info = spend_parser.parse_consumption_bytes(data, filename=f.filename)
                info["filename"] = f.filename
            else:
                body = request.get_json(silent=True)
                if not isinstance(body, dict):
                    return api_error(400, "INVALID_REQUEST", "JSON 본문 또는 파일(file)이 필요합니다.")
                text = str(body.get("text") or "")
                if not text.strip():
                    return api_error(400, "EMPTY_TEXT", "파싱할 텍스트가 비어 있습니다.")
                items, info = spend_parser.parse_consumption_text(text)
        except Exception as exc:  # 파서 예외로 500이 나지 않게
            return api_error(400, "PARSE_FAILED", "내역을 해석하지 못했습니다: %s" % str(exc)[:120])
        if not items:
            return jsonify({
                "ok": True, "items": [], "info": info,
                "hint": "거래를 찾지 못했습니다. 날짜·가맹점·금액이 한 줄에 있는 형식인지 확인해 주세요.",
            })
        return jsonify({"ok": True, "items": items, "info": info})

    # ---------- 리포트 ----------
    @app.post("/api/report")
    def api_report():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return api_error(400, "INVALID_REQUEST", "JSON 본문이 필요합니다.")
        transactions = body.get("transactions")
        if transactions is None:
            return api_error(400, "MISSING_TRANSACTIONS", "transactions(거래 목록)가 필요합니다.")
        period = str(body.get("period") or "all").strip().lower()
        if period not in PERIOD_KEYS:
            return api_error(400, "INVALID_PERIOD", "period는 all·week·4w 중 하나여야 합니다.")
        try:
            clean, _dropped = sanitize_transactions(transactions)
        except ValidationError as exc:
            return api_error(400, exc.code, exc.message)
        if not clean:
            return api_error(400, "NO_VALID_TRANSACTIONS", "유효한 거래가 없습니다. 데모를 불러오거나 CSV·문자를 넣어 주세요.")
        try:
            snap = service.get_snapshot(force=bool(body.get("force_refresh")))
        except SnapshotUnavailable as exc:
            status = exc.status if exc.status in (429, 503) else 503
            return api_error(status, exc.code, exc.message,
                             retry_after=exc.retry_after, details=exc.errors)
        week_start = snap.get("week_start")
        label = _period_label(week_start, period)
        rng = _period_range(week_start, period)
        period_range = ({"from": rng[0].isoformat(), "to": rng[1].isoformat()} if rng else None)
        counts = _period_counts(clean, week_start)
        filtered = _filter_period(clean, week_start, period)
        if not filtered:
            return api_error(400, "EMPTY_PERIOD",
                             "선택한 기간(%s)에 거래가 없습니다. 다른 기간을 선택해 주세요." % label,
                             period=period, period_label=label, period_range=period_range,
                             suggested_period="all", period_counts=counts)
        try:
            report = build_report(filtered, snap)
        except ValidationError as exc:
            return api_error(400, exc.code, exc.message)
        report["source"] = str(body.get("source") or "unknown")[:20]
        report["period_key"] = period
        report["period_label"] = label
        report["period_range"] = period_range
        report["period_counts"] = counts
        report["share"] = public_pages.share_info(report)
        return jsonify(report)

    @app.get("/api/snapshot")
    def api_snapshot():
        force = request.args.get("refresh", "").lower() in ("1", "true", "yes")
        try:
            snap = service.get_snapshot(force=force)
        except SnapshotUnavailable as exc:
            return api_error(exc.status if exc.status in (429, 503) else 503, exc.code,
                             exc.message, retry_after=exc.retry_after, details=exc.errors)
        summary = service.snapshot_summary(snap)
        summary["categories_detail"] = [{
            "id": c.get("id"), "label": c.get("label"), "key": c.get("key"),
            "name_ko": c.get("name_ko"), "week_start": c.get("week_start"),
        } for c in (snap.get("categories") or {}).values()]
        summary["attribution"] = dict(ATTRIBUTION)
        summary["fixed_notice"] = FIXED_NOTICE
        summary["ok"] = True
        return jsonify(summary)

    # ---------- 오류 ----------
    def _render_not_found(snap=None):
        views = public_pages.build_category_views(snap, language) if snap else []
        if not views:
            views = [{"id": r["id"], "label": r["label"], "internal_url": "/c/" + r["id"]}
                     for r in CATEGORY_RULES]
        return render_template(
            "not_found.html", categories=views,
            **_page_ctx(page_title="페이지를 찾을 수 없습니다 | 소비 격차 리포트",
                        page_description="요청한 페이지가 없습니다. 카테고리별 이번 주 GenRank AI 추천 순위를 볼 수 있습니다.")
        ), 404

    @app.errorhandler(404)
    def _not_found(_exc):
        if request.path.startswith("/api/"):
            return api_error(404, "NOT_FOUND", "없는 API 경로입니다.")
        snap, _err = _try_snapshot()
        return _render_not_found(snap)

    @app.errorhandler(405)
    def _method_not_allowed(_exc):
        if request.path.startswith("/api/"):
            return api_error(405, "METHOD_NOT_ALLOWED", "허용되지 않은 메서드입니다.")
        return "Method Not Allowed", 405

    @app.errorhandler(413)
    def _too_large(_exc):
        return api_error(413, "FILE_TOO_LARGE", "파일은 2MB 이하만 업로드할 수 있습니다.")

    @app.errorhandler(GenRankError)
    def _genrank_error(exc: GenRankError):
        status = exc.status if exc.status in (400, 401, 403, 404, 429, 503) else 503
        return api_error(status, exc.code, exc.message, retry_after=exc.retry_after)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=False)
