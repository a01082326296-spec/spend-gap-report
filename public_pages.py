# -*- coding: utf-8 -*-
"""공개 SSR 페이지 색인과 공유 요약 토큰.

- 카테고리 페이지(`/c/<id>`)와 브랜드 페이지(`/b/<slug>`)는 주간 스냅샷으로 만든다.
- 브랜드 페이지는 6개 카테고리 '상위 10개 행'에 있는 브랜드와, 이 서비스가 내 소비
  매칭에 쓰는 규칙(mapper)의 브랜드만 만든다. matrix 11위 이하 행·이력의 다른 브랜드 등
  스냅샷에 함께 들어 있는 나머지 브랜드는 페이지를 만들지 않는다(지수 전체 재배포 금지).
- 공유 리포트(`/r/<토큰>`)는 카테고리별 집계 요약 수치만 토큰에 담는다. 입력한 소비 내역
  원문(가맹점명·거래일시·카드 정보)은 서버에 저장하지 않으며 토큰에도 넣지 않는다.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
import zlib
from urllib.parse import quote

from mapper import CATEGORY_RULES, RULE_BY_ID, match_row_brand, normalize_text
from report_builder import _surface_leaders

TOP_N = 10
SHARE_VERSION = 1
SHARE_MAX_BUFFER = 16 * 1024
SHARE_TOKEN_MAX_LEN = 4096
GENRANK_SITE = "https://www.genrank.com"

SHARE_NOTICE = (
    "이 공유 페이지에는 카테고리별 집계 요약 수치만 링크에 담겨 있습니다. "
    "입력한 소비 내역 원문(가맹점명·거래일시 등)은 서버에 저장되지 않으며 이 링크에도 포함되지 않습니다."
)
SHARE_STORAGE_NOTE = "입력한 소비 내역은 서버에 저장하지 않습니다. 공유 링크에는 집계 요약 수치만 담깁니다."

_SLUG_SAFE = "-._~"


def _slug_key(slug) -> str:
    return str(slug or "").strip().casefold()


def quote_slug(slug) -> str:
    return quote(str(slug or ""), safe=_SLUG_SAFE)


def genrank_lang_prefix(language: str = "ko") -> str:
    lang = (language or "ko").strip().lower()
    if lang.startswith("ko"):
        return "ko-kr"
    if lang.startswith("en"):
        return "en-us"
    return lang or "ko-kr"


def genrank_category_url(key, language: str = "ko") -> str:
    return "%s/%s/c/%s" % (GENRANK_SITE, genrank_lang_prefix(language), quote(str(key or ""), safe=_SLUG_SAFE))


def genrank_brand_url(slug, language: str = "ko") -> str:
    return "%s/%s/e/%s" % (GENRANK_SITE, genrank_lang_prefix(language), quote(str(slug or ""), safe=_SLUG_SAFE))


def _to_rank(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 1 else None
    if isinstance(value, float):
        if value == value and value.is_integer() and value >= 1:
            return int(value)
        return None
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit() and int(s) >= 1:
            return int(s)
    return None


def _to_score(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if value == value else None
    try:
        f = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _delta(rank, previous_rank):
    r, p = _to_rank(rank), _to_rank(previous_rank)
    if r is None or p is None:
        return None
    return p - r


def _sorted_rows(rows) -> list[dict]:
    enriched = []
    idx = 0
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        rank = _to_rank(row.get("rank"))
        score = _to_score(row.get("score"))
        enriched.append((row, rank, score, idx))
        idx += 1
    enriched.sort(key=lambda item: (
        item[1] is None,
        item[1] if item[1] is not None else 0,
        item[2] is None,
        -(item[2] if item[2] is not None else 0.0),
        normalize_text(item[0].get("name") or "") or normalize_text(item[0].get("slug") or ""),
        str(item[0].get("slug") or "").lower(),
        item[3],
    ))
    return [e[0] for e in enriched]


def _history_by_slug(cat: dict) -> dict:
    out = {}
    body = cat.get("history") or {}
    for ent in body.get("entities") or []:
        if not isinstance(ent, dict):
            continue
        slug = str(ent.get("slug") or "").strip()
        if not slug:
            continue
        pts = []
        for p in (ent.get("points") or [])[-8:]:
            if isinstance(p, dict):
                pts.append({"week_start": p.get("week_start"), "rank": _to_rank(p.get("rank"))})
        out[_slug_key(slug)] = pts
    return out


def _top_domains(cat: dict, limit: int = 4) -> list[dict]:
    body = cat.get("citations") or {}
    out = []
    for d in body.get("domains") or []:
        if not isinstance(d, dict):
            continue
        out.append({
            "domain": d.get("domain"),
            "responses": d.get("responses"),
            "questions": d.get("questions"),
        })
        if len(out) >= limit:
            break
    return out


def build_category_views(snapshot: dict | None, language: str = "ko") -> list[dict]:
    """스냅샷의 6개 카테고리를 공개 페이지용으로 정리한다(상위 10개 행만)."""
    cats = (snapshot or {}).get("categories") or {}
    order = [cid for cid in RULE_BY_ID.keys() if cid in cats]
    views = []
    for cid in order:
        cat = cats.get(cid) or {}
        rule = RULE_BY_ID.get(cid) or {}
        rk_body = cat.get("rankings") or {}
        rows = _sorted_rows(rk_body.get("rankings") or [])[:TOP_N]
        hist = _history_by_slug(cat)
        rankings = []
        for row in rows:
            rank = _to_rank(row.get("rank"))
            prev = _to_rank(row.get("previous_rank"))
            slug = str(row.get("slug") or "").strip()
            rankings.append({
                "rank": rank,
                "name": row.get("name") or slug or "?",
                "slug": slug,
                "score": _to_score(row.get("score")),
                "previous_rank": prev,
                "delta": _delta(rank, prev),
                "genrank_url": genrank_brand_url(slug, language) if slug else None,
                "internal_url": "/b/" + quote_slug(slug) if slug else None,
            })
        top1_rows = [r for r in rankings if r["rank"] == 1]
        top1_names = []
        for r in top1_rows:
            if r["name"] not in top1_names:
                top1_names.append(r["name"])
        top1_label = ""
        if top1_names:
            top1_label = "·".join(top1_names) + (" (공동 1위)" if len(top1_names) > 1 else "")
        key = cat.get("key") or rule.get("key") or ""
        surface_leaders = []
        matrix = cat.get("matrix") or {}
        if matrix.get("surfaces"):
            for s in _surface_leaders(matrix):
                surface_leaders.append({
                    "surface": s.get("surface") or s.get("model_id") or "?",
                    "brand": s.get("brand"),
                    "slug": s.get("slug"),
                    "mentions": s.get("mentions"),
                    "trials": s.get("trials"),
                    "available": bool(s.get("available")),
                    "label": s.get("label"),
                })
        views.append({
            "id": cid,
            "label": cat.get("label") or rule.get("label") or cid,
            "name": cat.get("name_ko") or rule.get("label") or cid,
            "key": key,
            "week_start": cat.get("week_start") or (snapshot or {}).get("week_start"),
            "previous_week": cat.get("previous_week") or (snapshot or {}).get("previous_week"),
            "methodology_version": cat.get("methodology_version") or "",
            "genrank_url": genrank_category_url(key, language) if key else GENRANK_SITE,
            "internal_url": "/c/" + cid,
            "top1": top1_rows[0] if top1_rows else None,
            "top1_names": top1_names,
            "top1_label": top1_label,
            "rankings": rankings,
            "surface_leaders": surface_leaders,
            "citations": _top_domains(cat),
            "history": hist,
        })
    return views


def _appearance_from_view(view: dict, row: dict) -> dict:
    return {
        "category_id": view["id"],
        "category_label": view["label"],
        "category_name": view["name"],
        "category_key": view["key"],
        "category_url": view["internal_url"],
        "genrank_category_url": view["genrank_url"],
        "rank": row["rank"],
        "score": row["score"],
        "previous_rank": row["previous_rank"],
        "delta": row["delta"],
        "week_start": view["week_start"],
        "genrank_url": row["genrank_url"],
        "history": view["history"].get(_slug_key(row["slug"])) or [],
        "in_top10": True,
    }


def build_brand_index(snapshot: dict | None, language: str = "ko") -> dict:
    """허용 범위(6개 카테고리 상위 10개 행 + 내 소비 매칭 브랜드)의 브랜드 색인.

    키는 slug 소문자. 같은 브랜드가 여러 카테고리 상위 10행에 있으면 한 항목에 모은다.
    """
    views = build_category_views(snapshot, language)
    index = {}

    for view in views:
        rule = RULE_BY_ID.get(view["id"]) or {}
        for row in view["rankings"]:
            slug = row["slug"]
            if not slug:
                continue
            key = _slug_key(slug)
            ent = index.get(key)
            if ent is None:
                ent = {"slug": slug, "name": row["name"], "appearances": [], "aliases": [],
                       "matched_brand_only": False}
                index[key] = ent
            app = _appearance_from_view(view, row)
            if not any(a["category_id"] == app["category_id"] and a["rank"] == app["rank"]
                       and a["category_key"] == app["category_key"] for a in ent["appearances"]):
                ent["appearances"].append(app)
            # mapper의 내 소비 매칭 slug(예: starbucks)를 같은 항목의 별칭으로 연결한다.
            matched = match_row_brand({"slug": slug, "name": row["name"]}, rule)
            if matched:
                for brand in rule.get("brands") or []:
                    if (brand.get("slug") or brand.get("name")) != (matched.get("slug") or matched.get("name")):
                        continue
                    alias_key = _slug_key(brand.get("slug") or "")
                    if not alias_key or alias_key == key or alias_key in index:
                        continue
                    index[alias_key] = ent
                    ent["aliases"].append(alias_key)

    # 상위 10행에는 없지만 내 소비 매칭 규칙에 있는 브랜드도 최소 항목으로 허용한다.
    for rule in CATEGORY_RULES:
        cid = rule["id"]
        view = next((v for v in views if v["id"] == cid), None)
        if view is None:
            continue
        for brand in rule.get("brands") or []:
            alias_key = _slug_key(brand.get("slug") or "")
            if not alias_key or alias_key in index:
                continue
            matched_row = None
            matched_brand = None
            for row in view["rankings"]:
                matched_brand = match_row_brand({"slug": row["slug"], "name": row["name"]}, rule)
                if matched_brand and (matched_brand.get("slug") or matched_brand.get("name")) == (
                        brand.get("slug") or brand.get("name")):
                    matched_row = row
                    break
            if matched_row is not None:
                ent = index.get(_slug_key(matched_row["slug"]))
                if ent is not None:
                    index[alias_key] = ent
                    if alias_key not in ent["aliases"]:
                        ent["aliases"].append(alias_key)
                continue
            index[alias_key] = {
                "slug": brand.get("slug"),
                "name": brand.get("name") or brand.get("slug"),
                "appearances": [{
                    "category_id": view["id"],
                    "category_label": view["label"],
                    "category_name": view["name"],
                    "category_key": view["key"],
                    "category_url": view["internal_url"],
                    "genrank_category_url": view["genrank_url"],
                    "rank": None,
                    "score": None,
                    "previous_rank": None,
                    "delta": None,
                    "week_start": view["week_start"],
                    "genrank_url": (genrank_brand_url(brand.get("genrank_slug"), language)
                                    if brand.get("genrank_slug") else None),
                    "history": [],
                    "in_top10": False,
                }],
                "aliases": [],
                "matched_brand_only": True,
            }
    return index


def canonical_brands(snapshot: dict | None, language: str = "ko") -> list[dict]:
    """중복 별칭을 제거한 브랜드 항목 목록(사이트맵·목록용)."""
    index = build_brand_index(snapshot, language)
    seen, out = set(), []
    for ent in index.values():
        if id(ent) in seen:
            continue
        seen.add(id(ent))
        if ent.get("slug"):
            out.append(ent)
    out.sort(key=lambda e: (_slug_key(e.get("name")), _slug_key(e.get("slug"))))
    return out


def find_brand(snapshot: dict | None, slug: str, language: str = "ko") -> dict | None:
    entry = build_brand_index(snapshot, language).get(_slug_key(slug))
    if entry is None:
        return None
    # 표시용으로 같은 항목을 가리키는 별칭 키는 숨긴다.
    out = dict(entry)
    out["appearances"] = sorted(out.get("appearances") or [],
                                key=lambda a: (a["rank"] is None, a["rank"] or 0, a["category_label"]))
    return out


# ---------- 공유 요약 토큰(요약 수치만 URL에, 서버 저장 0) ----------

def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(token: str) -> bytes:
    pad = "=" * (-len(token) % 4)
    return base64.urlsafe_b64decode(token + pad)


def build_share_payload(report: dict) -> dict:
    """리포트에서 집계 요약 수치만 뽑는다(입력 원문·가맹점명 없음)."""
    s = report.get("summary") or {}
    cats = []
    for c in (report.get("categories") or [])[:12]:
        cats.append({
            "i": str(c.get("id") or "")[:24],
            "l": str(c.get("label") or "")[:40],
            "t": str(c.get("top1_label") or "")[:80] or None,
            "s": int(c.get("top1_share_pct") or 0),
            "m": int(c.get("my_total") or 0),
            "a": int(c.get("top1_spend") or 0),
            "k": str(c.get("category_key") or "")[:80] or None,
        })
    period = s.get("period") or {}
    return {
        "v": SHARE_VERSION,
        "sm": 1 if report.get("sample") else 0,
        "w": str(report.get("week_start") or "")[:10],
        "te": int(s.get("total_expense") or 0),
        "we": int(s.get("weighted_expense") or 0),
        "ts": int(s.get("top1_spend") or 0),
        "al": int(s.get("top1_alignment_pct") or 0),
        "a3": int(s.get("top3_alignment_pct") or 0),
        "gl": str(s.get("gap_label") or "")[:20],
        "gk": str(s.get("gap_level") or "")[:12],
        "ca": int(s.get("categories_analyzed") or 0),
        "gc": int(s.get("gap_category_count") or 0),
        "n": int(s.get("expense_count") or 0),
        "pf": str(period.get("from") or "")[:10] or None,
        "pt": str(period.get("to") or "")[:10] or None,
        "pl": str(report.get("period_label") or "")[:40] or None,
        "c": cats,
    }


def encode_share_token(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return _b64encode(zlib.compress(raw, 9))


def share_info(report: dict) -> dict:
    token = encode_share_token(build_share_payload(report))
    return {"token": token, "path": "/r/" + token, "notice": SHARE_NOTICE}


def _clean_int(value, default: int = 0, lo: int = -10**12, hi: int = 10**12) -> int:
    if isinstance(value, bool):
        return default
    try:
        v = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _clean_str(value, max_len: int = 120):
    if value is None:
        return None
    s = str(value).strip()
    return s[:max_len] if s else None


def decode_share_token(token: str) -> dict | None:
    if not isinstance(token, str) or not token or len(token) > SHARE_TOKEN_MAX_LEN:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        return None
    try:
        raw = _b64decode(token)
        if len(raw) > 8192:
            return None
        data = zlib.decompressobj().decompress(raw, SHARE_MAX_BUFFER)
        obj = json.loads(data.decode("utf-8"))
    except (ValueError, binascii.Error, zlib.error, UnicodeDecodeError):
        return None
    if not isinstance(obj, dict) or obj.get("v") != SHARE_VERSION:
        return None
    out = {
        "sample": bool(obj.get("sm")),
        "week_start": _clean_str(obj.get("w"), 10),
        "total_expense": _clean_int(obj.get("te")),
        "weighted_expense": _clean_int(obj.get("we")),
        "top1_spend": _clean_int(obj.get("ts")),
        "top1_alignment_pct": _clean_int(obj.get("al"), 0, 0, 100),
        "top3_alignment_pct": _clean_int(obj.get("a3"), 0, 0, 100),
        "gap_label": _clean_str(obj.get("gl"), 20) or "",
        "gap_level": _clean_str(obj.get("gk"), 12) or "",
        "categories_analyzed": _clean_int(obj.get("ca"), 0, 0, 12),
        "gap_category_count": _clean_int(obj.get("gc"), 0, 0, 12),
        "expense_count": _clean_int(obj.get("n"), 0, 0, 100000),
        "period_from": _clean_str(obj.get("pf"), 10),
        "period_to": _clean_str(obj.get("pt"), 10),
        "period_label": _clean_str(obj.get("pl"), 40),
    }
    cats = []
    raw_cats = obj.get("c")
    if isinstance(raw_cats, list):
        for c in raw_cats[:12]:
            if not isinstance(c, dict):
                continue
            cats.append({
                "id": _clean_str(c.get("i"), 24) or "",
                "label": _clean_str(c.get("l"), 40) or "",
                "top1_label": _clean_str(c.get("t"), 80) or "",
                "top1_share_pct": _clean_int(c.get("s"), 0, 0, 100),
                "my_total": _clean_int(c.get("m"), 0, 0, 10**12),
                "top1_spend": _clean_int(c.get("a"), 0, 0, 10**12),
                "category_key": _clean_str(c.get("k"), 80),
            })
    out["categories"] = cats
    return out


# ---------- 사이트맵 ----------

def sitemap_paths(snapshot: dict | None, language: str = "ko") -> list[str]:
    paths = ["/", "/how"]
    if not snapshot:
        return paths
    for view in build_category_views(snapshot, language):
        paths.append(view["internal_url"])
    for ent in canonical_brands(snapshot, language):
        paths.append("/b/" + quote_slug(ent["slug"]))
    return paths


def build_sitemap_xml(base_url: str, snapshot: dict | None, language: str = "ko") -> str:
    from xml.sax.saxutils import escape
    base = str(base_url or "").rstrip("/")
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for path in sitemap_paths(snapshot, language):
        loc = base + path
        lines.append("  <url><loc>%s</loc></url>" % escape(loc))
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def build_home_ssr(snapshot: dict | None, language: str = "ko") -> dict | None:
    if not snapshot:
        return None
    return {
        "week_start": snapshot.get("week_start"),
        "previous_week": snapshot.get("previous_week"),
        "built_at": snapshot.get("built_at"),
        "sample": bool(snapshot.get("sample")),
        "categories": build_category_views(snapshot, language),
    }
