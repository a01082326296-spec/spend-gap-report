# -*- coding: utf-8 -*-
"""소비 격차 리포트 — AI가 고른 1위, 나는 어디에 썼나 (GenRank 2027 개발 트랙 프로토타입).

Flask 서버:
- `/api/demo`   합성 데모 120건
- `/api/parse`  소비 CSV·TSV·문자 파서 (요청 안에서만 처리, 저장 없음)
- `/api/report` 소비 내역 × GenRank.com API v2 주간 스냅샷 → 격차 리포트
- `/api/snapshot` 주간 스냅샷 상태·갱신
- `/api/health` 모드(실 API / 샘플)와 측정 주

GenRank API 키는 환경변수 GENRANK_API_KEY로만 읽는다. 브라우저에는 절대 내려보내지 않는다.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request

import parser as spend_parser
from cache_store import CacheStore
from genrank_client import GenRankClient, GenRankError
from mock_data import MockGenRankClient
from report_builder import (FIXED_NOTICE, ATTRIBUTION, ValidationError, build_report,
                            sanitize_transactions)
from snapshot_service import (SnapshotService, SnapshotUnavailable,
                              load_category_key_overrides, parse_category_ids)

BASE_DIR = Path(__file__).resolve().parent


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
    key_overrides = load_category_key_overrides(cfg("GENRANK_CATEGORY_KEYS", ""))
    category_ids = parse_category_ids(cfg("GENRANK_SNAPSHOT_CATEGORIES", ""), key_overrides)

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
    app.extensions["genrank"] = {
        "client": client, "cache": cache, "service": service, "sample": use_sample,
        "language": language, "category_ids": category_ids,
    }

    def api_error(status: int, code: str, message: str, **extra):
        payload = {"ok": False, "error": {"status": status, "code": code, "message": message}}
        payload["error"].update({k: v for k, v in extra.items() if v is not None})
        return jsonify(payload), status

    def _metadata() -> dict:
        return {
            "service": "소비 격차 리포트",
            "week_start": None,
            "attribution": dict(ATTRIBUTION),
            "fixed_notice": FIXED_NOTICE,
        }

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
        return render_template("index.html", attribution=ATTRIBUTION, fixed_notice=FIXED_NOTICE)

    # ---------- 상태 ----------
    @app.get("/api/health")
    def api_health():
        out = {
            "ok": True,
            "mode": "sample" if use_sample else "live",
            "sample": use_sample,
            "has_api_key": bool(api_key) and not force_sample,
            "language": language,
            "category_ids": category_ids,
            "attribution": dict(ATTRIBUTION),
            "fixed_notice": FIXED_NOTICE,
            "week_start": None,
            "snapshot_built_at": None,
            "snapshot_ready": False,
            "sample_note": None,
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
        except SnapshotUnavailable as exc:
            out["week_start_error"] = {"code": exc.code, "message": exc.message,
                                       "retry_after": exc.retry_after}
        if use_sample:
            from mock_data import SAMPLE_NOTICE
            out["sample_note"] = SAMPLE_NOTICE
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
        try:
            report = build_report(clean, snap)
        except ValidationError as exc:
            return api_error(400, exc.code, exc.message)
        report["source"] = str(body.get("source") or "unknown")[:20]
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
    @app.errorhandler(404)
    def _not_found(_exc):
        if request.path.startswith("/api/"):
            return api_error(404, "NOT_FOUND", "없는 API 경로입니다.")
        return render_template("index.html", attribution=ATTRIBUTION,
                               fixed_notice=FIXED_NOTICE), 404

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
