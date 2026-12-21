# -*- coding: utf-8 -*-
"""샘플(모의) 모드용 GenRank API v2 응답 생성기.

- GENRANK_API_KEY가 없을 때, 공식 API v2 문서(https://www.genrank.com/api/v2/docs.md)의
  응답 형태를 그대로 따라 샘플 응답을 만든다. 모든 값은 합성 샘플이며 실제 측정값이 아니다.
- 측정 주(week_start)는 "일요일 00:00 KST 시작" 규칙에 맞춰 가장 최근 일요일을 쓴다.
- 도메인 예시(news.example.com 등)와 브랜드 수치는 모두 샘플이다.
"""
from __future__ import annotations

import hashlib
import math
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))

SAMPLE_NOTICE = "샘플 모드: GENRANK_API_KEY가 설정되지 않아 공식 응답 구조에 맞춘 합성 샘플 데이터를 표시합니다."

MOCK_MODELS = [
    {"model_id": "openai/gpt-chat-sample", "name": "ChatGPT", "provider": "OpenAI",
     "weight": 0.25, "effective_from": "2026-01-04", "web_search": True, "collection": "api"},
    {"model_id": "naver/ai-briefing-sample", "name": "네이버 AI 브리핑", "provider": "NAVER",
     "weight": 0.20, "effective_from": "2026-01-04", "web_search": True, "collection": "serp"},
    {"model_id": "naver/ai-tab-sample", "name": "네이버 AI탭", "provider": "NAVER",
     "weight": 0.15, "effective_from": "2026-01-04", "web_search": True, "collection": "serp"},
    {"model_id": "anthropic/claude-sample", "name": "Claude", "provider": "Anthropic",
     "weight": 0.15, "effective_from": "2026-01-04", "web_search": True, "collection": "api"},
    {"model_id": "google/gemini-sample", "name": "Gemini", "provider": "Google",
     "weight": 0.15, "effective_from": "2026-01-04", "web_search": True, "collection": "api"},
    {"model_id": "google/ai-overview-sample", "name": "구글 AI 개요", "provider": "Google",
     "weight": 0.10, "effective_from": "2026-01-04", "web_search": True, "collection": "serp"},
]

MODEL_NAME_BY_ID = {m["model_id"]: m["name"] for m in MOCK_MODELS}
MODEL_ID_BY_NAME = {m["name"]: m["model_id"] for m in MOCK_MODELS}

# 카테고리별 샘플 카탈로그. brands 순서 = 샘플 순위(1위부터).
CATALOG = {
    "coffee": {
        "key": "products-food-coffee",
        "name_ko": "커피",
        "name_en": "Coffee",
        "parent_key": "products-food",
        "search": "커피",
        "brands": [
            {"slug": "starbucks", "name": "스타벅스", "rank": 1, "previous_rank": 1},
            {"slug": "mega-coffee", "name": "메가커피", "rank": 2, "previous_rank": 3},
            {"slug": "compose-coffee", "name": "컴포즈커피", "rank": 3, "previous_rank": 2},
            {"slug": "twosome-place", "name": "투썸플레이스", "rank": 4, "previous_rank": 4},
            {"slug": "ediya-coffee", "name": "이디야커피", "rank": 5, "previous_rank": 5},
            {"slug": "coffee-bean", "name": "커피빈", "rank": 6, "previous_rank": 6},
        ],
        "surface_leaders": {
            "ChatGPT": "스타벅스",
            "네이버 AI 브리핑": "메가커피",
            "네이버 AI탭": "메가커피",
            "Claude": "스타벅스",
            "Gemini": "투썸플레이스",
            "구글 AI 개요": "스타벅스",
        },
        "citations": [
            ("news.example.com", "media", 18, 7, 4),
            ("reviews.example.com", "community", 13, 6, 3),
            ("guide.example.com", "portal", 9, 4, 2),
        ],
    },
    "delivery": {
        "key": "services-food",
        "name_ko": "음식 배달 및 밀키트",
        "name_en": "Food Delivery & Meal Kits",
        "parent_key": "services",
        "search": "배달",
        "brands": [
            {"slug": "baemin", "name": "배달의민족", "rank": 1, "previous_rank": 1},
            {"slug": "coupang-eats", "name": "쿠팡이츠", "rank": 2, "previous_rank": 2},
            {"slug": "yogiyo", "name": "요기요", "rank": 3, "previous_rank": 3},
            {"slug": "ttaenggyeoyo", "name": "땡겨요", "rank": 4, "previous_rank": 5},
            {"slug": "wemake-price", "name": "위메프오", "rank": 5, "previous_rank": 4},
            {"slug": "baedal-teukgeup", "name": "배달특급", "rank": 6, "previous_rank": 6},
        ],
        "surface_leaders": {
            "ChatGPT": "배달의민족",
            "네이버 AI 브리핑": "배달의민족",
            "네이버 AI탭": "쿠팡이츠",
            "Claude": "배달의민족",
            "Gemini": "배달의민족",
            "구글 AI 개요": "요기요",
        },
        "citations": [
            ("news.example.com", "media", 16, 6, 4),
            ("reviews.example.com", "community", 14, 7, 3),
            ("guide.example.com", "portal", 8, 4, 2),
        ],
    },
    "ecommerce": {
        "key": "software-ecommerce",
        "name_ko": "이커머스 및 쇼핑",
        "name_en": "E-commerce & Shopping",
        "parent_key": "software",
        "search": "이커머스",
        "brands": [
            {"slug": "coupang", "name": "쿠팡", "rank": 1, "previous_rank": 2},
            {"slug": "naver-shopping", "name": "네이버쇼핑", "rank": 2, "previous_rank": 1},
            {"slug": "musinsa", "name": "무신사", "rank": 3, "previous_rank": 3},
            {"slug": "11st", "name": "11번가", "rank": 4, "previous_rank": 4},
            {"slug": "gmarket", "name": "G마켓", "rank": 5, "previous_rank": 5},
            {"slug": "smartstore", "name": "스마트스토어", "rank": 6, "previous_rank": 6},
        ],
        "surface_leaders": {
            "ChatGPT": "쿠팡",
            "네이버 AI 브리핑": "네이버쇼핑",
            "네이버 AI탭": "네이버쇼핑",
            "Claude": "쿠팡",
            "Gemini": "쿠팡",
            "구글 AI 개요": "쿠팡",
        },
        "citations": [
            ("news.example.com", "media", 21, 8, 5),
            ("reviews.example.com", "community", 12, 5, 3),
            ("guide.example.com", "portal", 7, 4, 2),
        ],
    },
    "fashion": {
        "key": "products-fashion",
        "name_ko": "패션 및 의류",
        "name_en": "Fashion & Apparel",
        "parent_key": "products",
        "search": "패션 및 의류",
        "brands": [
            {"slug": "uniqlo", "name": "유니클로", "rank": 1, "previous_rank": 1},
            {"slug": "musinsa-standard", "name": "무신사 스탠다드", "rank": 2, "previous_rank": 2},
            {"slug": "cartier", "name": "Cartier", "rank": 3, "previous_rank": 3},
            {"slug": "spao", "name": "SPAO", "rank": 4, "previous_rank": 4},
            {"slug": "the-north-face", "name": "노스페이스", "rank": 5, "previous_rank": 5},
            {"slug": "andar", "name": "안다르", "rank": 6, "previous_rank": 6},
            {"slug": "nike", "name": "나이키", "rank": 7, "previous_rank": 7},
            {"slug": "xexymix", "name": "젝시믹스", "rank": 8, "previous_rank": 9},
            {"slug": "levis", "name": "리바이스", "rank": 9, "previous_rank": 13},
            {"slug": "topten", "name": "탑텐", "rank": 10, "previous_rank": 8},
        ],
        "surface_leaders": {
            "ChatGPT": "유니클로",
            "네이버 AI 브리핑": "무신사 스탠다드",
            "네이버 AI탭": "무신사 스탠다드",
            "Claude": "유니클로",
            "Gemini": "유니클로",
            "구글 AI 개요": "유니클로",
        },
        "citations": [
            ("news.example.com", "media", 14, 6, 4),
            ("reviews.example.com", "community", 11, 5, 3),
            ("guide.example.com", "portal", 7, 3, 2),
        ],
    },
    "ott": {
        "key": "software-entertainment-videostreaming",
        "name_ko": "영상 스트리밍 앱",
        "name_en": "Video Streaming Apps",
        "parent_key": "software-entertainment",
        "search": "영상 스트리밍 앱",
        "brands": [
            {"slug": "netflix", "name": "넷플릭스", "rank": 1, "previous_rank": 1},
            {"slug": "tving", "name": "TVING", "rank": 2, "previous_rank": 2},
            {"slug": "coupang-play", "name": "쿠팡플레이", "rank": 3, "previous_rank": 3},
            {"slug": "disney-plus", "name": "디즈니+", "rank": 4, "previous_rank": 4},
            {"slug": "wavve", "name": "Wavve", "rank": 5, "previous_rank": 5},
            {"slug": "watcha", "name": "왓챠", "rank": 6, "previous_rank": 7},
        ],
        "surface_leaders": {
            "ChatGPT": "넷플릭스",
            "네이버 AI 브리핑": "TVING",
            "네이버 AI탭": "TVING",
            "Claude": "넷플릭스",
            "Gemini": "넷플릭스",
            "구글 AI 개요": "넷플릭스",
        },
        "citations": [
            ("news.example.com", "media", 19, 7, 5),
            ("reviews.example.com", "community", 10, 5, 3),
            ("guide.example.com", "portal", 8, 4, 2),
        ],
    },
    "telecom": {
        "key": "services-telecom",
        "name_ko": "통신",
        "name_en": "Telecommunications",
        "parent_key": "services",
        "search": "통신",
        "brands": [
            {"slug": "skt", "name": "SKT", "rank": 1, "previous_rank": 1},
            {"slug": "kt", "name": "KT", "rank": 2, "previous_rank": 2},
            {"slug": "lgu-plus", "name": "LG U+", "rank": 3, "previous_rank": 3},
            {"slug": "mvno", "name": "알뜰폰", "rank": 4, "previous_rank": 4},
        ],
        "surface_leaders": {
            "ChatGPT": "SKT",
            "네이버 AI 브리핑": "SKT",
            "네이버 AI탭": "SKT",
            "Claude": "KT",
            "Gemini": "SKT",
            "구글 AI 개요": "SKT",
        },
        "citations": [
            ("news.example.com", "media", 9, 4, 3),
            ("guide.example.com", "portal", 7, 3, 2),
            ("reviews.example.com", "community", 5, 3, 2),
        ],
    },
}

CATEGORY_ID_BY_KEY = {c["key"]: cid for cid, c in CATALOG.items()}


def _h(*parts) -> int:
    raw = "|".join(str(p) for p in parts).encode("utf-8")
    return int(hashlib.sha1(raw).hexdigest()[:8], 16)


def kst_today(now: datetime | None = None) -> date:
    if now is None:
        now = datetime.now(KST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=KST)
    return now.astimezone(KST).date()


def latest_sunday_kst(today: date | None = None) -> str:
    """가장 최근 일요일(오늘이 일요일이면 오늘)을 YYYY-MM-DD로 돌려준다."""
    d = today or kst_today()
    days_since_sunday = (d.weekday() + 1) % 7  # 월=0 … 일=6 → 지난 일요일로부터 지난 일수
    return (d - timedelta(days=days_since_sunday)).isoformat()


def shift_week(week_start: str, weeks: int) -> str:
    return (date.fromisoformat(week_start) + timedelta(days=7 * weeks)).isoformat()


def _weeks_ending(week_start: str, count: int) -> list[str]:
    return [shift_week(week_start, -(count - 1 - i)) for i in range(count)]


def _meta(generated: str) -> dict:
    return {"generated_at": generated, "sample": True, "methodology_version": "sample-2.6"}


def _category_brief(cat: dict) -> dict:
    return {
        "key": cat["key"], "name_ko": cat["name_ko"], "name_en": cat["name_en"],
        "level": 3, "geo_mode": "country", "parent_key": cat["parent_key"],
        "questions": 12, "regional_questions": 0, "brands": len(cat["brands"]),
    }


def _leaders(cat: dict) -> list[dict]:
    out = []
    for b in cat["brands"][:3]:
        out.append({
            "id": "ent-" + b["slug"], "slug": b["slug"], "name": b["name"],
            "score": round(100.0 - (b["rank"] - 1) * 6.5 + (_h(b["slug"]) % 7) / 10.0, 1),
        })
    return out


def _rank_rows(cat: dict, week_start: str) -> list[dict]:
    rows = []
    for b in cat["brands"]:
        score = round(100.0 - (b["rank"] - 1) * 6.5 + (_h(b["slug"], week_start) % 11) / 10.0, 1)
        rows.append({
            "id": "ent-" + b["slug"], "slug": b["slug"], "name": b["name"],
            "rank": b["rank"], "score": score, "previous_rank": b["previous_rank"],
        })
    return rows


def _matrix_body(cat: dict, week_start: str, limit: int) -> dict:
    surfaces = [{"model_id": m["model_id"], "name": m["name"], "role": "scored", "weight": m["weight"]}
                for m in MOCK_MODELS]
    rows = []
    for b in cat["brands"][:max(1, min(limit, len(cat["brands"])))]:
        cells = []
        total_mentions = 0
        for m in MOCK_MODELS:
            leader_name = cat["surface_leaders"].get(m["name"])
            base = max(6, 42 - (b["rank"] - 1) * 7)
            if leader_name == b["name"]:
                base += 22
            mentions = base + (_h(b["slug"], m["model_id"]) % 5)
            trials = 120
            total_mentions += mentions
            cells.append({"model_id": m["model_id"], "trials": trials, "mentions": mentions})
        rows.append({
            "id": "ent-" + b["slug"], "slug": b["slug"], "name": b["name"],
            "rank": b["rank"], "pinned": False, "cells": cells,
            "total": {"trials": 120, "mentions": total_mentions},
        })
    return {
        "meta": _meta(week_start + "T00:00:00Z"),
        "category": _category_brief(cat),
        "window": {"from_week": shift_week(week_start, -3), "to_week": week_start, "weeks": 4},
        "surfaces": surfaces,
        "rows": rows,
    }


def _history_body(cat: dict, week_start: str, weeks: int, top: int) -> dict:
    weeks = max(1, min(int(weeks or 8), 104))
    week_list = _weeks_ending(week_start, weeks)
    entities = []
    brand_count = len(cat["brands"])
    for b in cat["brands"][:max(1, top)]:
        points = []
        cur = b["rank"]
        prev = b["previous_rank"]
        for i, wk in enumerate(week_list):
            back = len(week_list) - 1 - i  # 0 = 최신 주
            if back == 0:
                rank = b["rank"]
            elif back == 1:
                rank = b["previous_rank"]
            else:
                step = (_h(b["slug"], wk) % 3) - 1  # -1, 0, +1
                rank = prev + step
                rank = max(1, min(brand_count, rank))
                if rank == prev and _h(b["slug"], wk, "nudge") % 2 == 0:
                    rank = max(1, min(brand_count, rank + (1 if rank < brand_count else -1)))
            points.append({
                "week_start": wk, "entity_id": "ent-" + b["slug"],
                "rank": rank, "score": round(100.0 - (rank - 1) * 6.3, 1),
            })
            prev = rank
            cur = rank
        entities.append({
            "id": "ent-" + b["slug"], "slug": b["slug"], "name": b["name"],
            "current_rank": b["rank"], "points": points,
        })
    return {
        "meta": _meta(week_start + "T00:00:00Z"),
        "category": _category_brief(cat),
        "weeks": [{"week_start": w, "methodology_version": "sample-2.6"} for w in week_list],
        "entities": entities,
    }


def _citations_body(cat: dict, week_start: str, limit: int) -> dict:
    domains = []
    for domain, dtype, responses, questions, models in cat["citations"][:max(1, limit)]:
        by_model = []
        for idx, m in enumerate(MOCK_MODELS):
            n = max(0, int(round(responses * 0.22)) + (1 if (idx + len(domain)) % 3 == 0 else 0))
            by_model.append({"model_id": m["model_id"], "responses": n, "questions": max(1, n // 2),
                             "answers": 6})
        domains.append({
            "domain": domain, "type": dtype, "responses": responses, "questions": questions,
            "models": models, "by_model": by_model,
            "urls": [{"url": "https://%s/%s-sample" % (domain, cat["key"]),
                      "title": "샘플 인용 페이지", "responses": max(1, responses // 2)}],
        })
    week_list = [shift_week(week_start, -i) for i in range(4)]
    return {
        "meta": _meta(week_start + "T00:00:00Z"),
        "category": _category_brief(cat),
        "week_start": week_start,
        "weeks": week_list,
        "answers": [{"model_id": m["model_id"], "asked": 12, "answers": 12, "cited_answers": 9}
                    for m in MOCK_MODELS],
        "types": [{"type": "media", "by_model": [{"model_id": m["model_id"], "responses": 8,
                                                  "questions": 4, "answers": 12} for m in MOCK_MODELS]}],
        "domains": domains,
    }


class MockGenRankClient:
    """GenRankClient와 같은 `.get(path, params)` 인터페이스를 가진 샘플 응답기."""

    is_mock = True

    def __init__(self, week_start: str | None = None, today: date | None = None):
        self.week_start = week_start or latest_sunday_kst(today)
        self.language = "ko"
        self.calls = 0

    def __repr__(self) -> str:
        return "<MockGenRankClient week_start=%s>" % self.week_start

    def _find_cat(self, key: str):
        cid = CATEGORY_ID_BY_KEY.get(key)
        if cid is None:
            return None, None
        return cid, CATALOG[cid]

    def _err(self, status: int, code: str, message: str):
        from genrank_client import GenRankError
        return GenRankError(status, code, message)

    def get(self, path: str, params: dict | None = None):
        self.calls += 1
        p = dict(params or {})
        meta = {"from_cache": False, "not_modified": False, "etag": None,
                "stale_since": None, "mock": True}
        gen = self.week_start + "T00:00:00Z"

        if path == "/runs":
            weeks = max(1, min(int(p.get("weeks") or 4), 26))
            runs = []
            for wk in _weeks_ending(self.week_start, weeks):
                runs.append({
                    "id": "run-" + wk, "week_start": wk, "scope": "national", "language": "ko",
                    "trigger_type": "scheduled", "status": "completed",
                    "questions_total": 6549, "questions_completed": 6549,
                    "started_at": wk + "T00:05:00Z", "completed_at": wk + "T04:10:00Z",
                    "routes": {"batch": 4200, "direct": 1800, "openrouter": 549},
                })
            return {"meta": _meta(gen), "runs": runs}, meta

        if path == "/models":
            return {"meta": _meta(gen), "models": MOCK_MODELS, "retired": []}, meta

        if path == "/categories":
            q = (p.get("q") or "").strip().lower()
            cats = []
            for cid, cat in CATALOG.items():
                hay = " ".join([cid, cat["key"], cat["name_ko"], cat["name_en"], cat["search"]]).lower()
                if q and q not in hay:
                    continue
                item = _category_brief(cat)
                item["leaders"] = _leaders(cat)
                kind = "exact" if q and q == cat["name_ko"].lower() else "name"
                item["match"] = {"kind": kind, "score": 0.95 if kind == "exact" else 0.72}
                cats.append(item)
            return {"meta": _meta(gen), "total": len(cats), "categories": cats}, meta

        parts = [x for x in path.split("/") if x]
        if len(parts) >= 2 and parts[0] == "categories":
            key = parts[1]
            cid, cat = self._find_cat(key)
            if cat is None:
                raise self._err(404, "NOT_FOUND", "No such category in this sample index")
            if len(parts) == 2:
                body = {"meta": _meta(gen), "category": _category_brief(cat), "ancestors": [],
                        "children": [], "rollup": {"weeks_measured": 8},
                        "latest_week": self.week_start}
                return body, meta
            sub = parts[2]
            if sub == "rankings":
                wk = p.get("week") or self.week_start
                if wk not in _weeks_ending(self.week_start, 8):
                    raise self._err(404, "WEEK_NOT_MEASURED", "Nothing was measured for that week")
                limit = max(1, min(int(p.get("limit") or 50), 100))
                body = {
                    "meta": _meta(gen), "category": _category_brief(cat),
                    "week_start": wk, "previous_week": shift_week(wk, -1),
                    "methodology_version": "sample-2.6", "total": len(cat["brands"]),
                    "offset": 0, "rankings": _rank_rows(cat, wk)[:limit],
                }
                return body, meta
            if sub == "matrix":
                limit = max(1, min(int(p.get("limit") or 15), 50))
                return _matrix_body(cat, self.week_start, limit), meta
            if sub == "history":
                weeks = int(p.get("weeks") or 26)
                top = int(p.get("top") or 10)
                return _history_body(cat, self.week_start, weeks, top), meta
            if sub == "citations":
                limit = int(p.get("limit") or 20)
                return _citations_body(cat, self.week_start, limit), meta

        raise self._err(404, "NOT_FOUND", "Unknown sample route: " + path)
