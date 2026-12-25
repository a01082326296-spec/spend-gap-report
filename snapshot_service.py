# -*- coding: utf-8 -*-
"""주간 스냅샷 서비스.

GenRank API v2 호출을 사용자 요청마다 반복하지 않고, 측정 주(일요일 시작)마다
필요한 카테고리의 응답(rankings·matrix·history·citations)을 한 번만 모아 캐시한다.

호출 예산(사이트 발급 키 10/분·100/일·1,000/월 기준):
- `/runs` 1회 + `/models` 1회 + 카테고리마다 [검색 1 + rankings·matrix·history·citations 4] = 카테고리당 5회
- 기본 6개 카테고리 → 주 1회 약 32회. 이미 받은 카테고리는 다시 호출하지 않는다(증분).
"""
from __future__ import annotations

import json
import os
import time
from datetime import date, datetime, timedelta, timezone

from cache_store import CacheStore, utc_now_iso
from genrank_client import GenRankError
from mapper import DEFAULT_CATEGORY_IDS, RULE_BY_ID, get_rule

KST = timezone(timedelta(hours=9))


class SnapshotUnavailable(Exception):
    def __init__(self, message: str, code: str = "SNAPSHOT_UNAVAILABLE",
                 status: int = 503, retry_after: int | None = None, errors: list | None = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status
        self.retry_after = retry_after
        self.errors = errors or []

    def to_dict(self) -> dict:
        out = {"status": self.status, "code": self.code, "message": self.message,
               "errors": self.errors}
        if self.retry_after is not None:
            out["retry_after"] = self.retry_after
        return out


def previous_week(week_start: str) -> str:
    return (date.fromisoformat(week_start) - timedelta(days=7)).isoformat()


def parse_category_ids(raw: str | None, overrides: dict | None = None) -> list[str]:
    if raw:
        ids = [x.strip() for x in str(raw).split(",") if x.strip()]
        valid = [x for x in ids if x in RULE_BY_ID]
        if valid:
            return valid
    if overrides:
        ids = [x for x in overrides.keys() if x in RULE_BY_ID]
        if ids:
            return ids
    return list(DEFAULT_CATEGORY_IDS)


class SnapshotService:
    LATEST_WEEK_TTL = 300.0

    def __init__(self, client, cache: CacheStore, language: str = "ko",
                 category_ids: list[str] | None = None,
                 category_key_overrides: dict | None = None):
        self.client = client
        self.cache = cache
        self.language = language or "ko"
        self.category_ids = [c for c in (category_ids or DEFAULT_CATEGORY_IDS) if c in RULE_BY_ID]
        if not self.category_ids:
            self.category_ids = list(DEFAULT_CATEGORY_IDS)
        self.key_overrides = dict(category_key_overrides or {})
        self._latest = {"week": None, "at": 0.0}

    @property
    def is_sample(self) -> bool:
        return bool(getattr(self.client, "is_mock", False))

    @property
    def origin(self) -> str:
        """이 서비스가 지금 읽는 데이터의 출처 — 실 API 스냅샷인지 합성 샘플인지."""
        return "sample_mock" if self.is_sample else "live_api"

    @staticmethod
    def _origin_of(snap: dict) -> str:
        """스냅샷의 출처 표기. origin이 없는 이전 캐시는 sample 플래그로 추정한다."""
        origin = snap.get("origin")
        if origin in ("live_api", "sample_mock"):
            return origin
        return "sample_mock" if snap.get("sample") else "live_api"

    def _snapshot_key(self, week: str) -> str:
        # 샘플(합성) 스냅샷은 실 API 스냅샷 캐시와 분리한다 — 실측 캐시를 합성으로, 합성을 실측으로
        # 잘못 표시하거나 서로 덮어쓰지 않게 하기 위해서다(실 API 키는 snapshot:<lang>:<week> 그대로).
        suffix = ":sample" if self.is_sample else ""
        return "snapshot:%s:%s%s" % (self.language, week, suffix)

    def _latest_pointer_key(self) -> str:
        suffix = ":sample" if self.is_sample else ""
        return "snapshot_latest:%s%s" % (self.language, suffix)

    # ----- 측정 주 확인 -----
    def latest_week(self, force: bool = False) -> str:
        now = time.time()
        if not force and self._latest["week"] and now - self._latest["at"] < self.LATEST_WEEK_TTL:
            return self._latest["week"]
        try:
            body, _ = self.client.get("/runs", {"language": self.language, "weeks": 4,
                                                 "scope": "national"})
        except GenRankError as exc:
            raise SnapshotUnavailable("측정 주를 확인하지 못했습니다: %s" % exc.message,
                                      status=exc.status if exc.status >= 400 else 503,
                                      retry_after=exc.retry_after,
                                      errors=[dict(category_id=None, **exc.to_dict())])
        runs = body.get("runs") or []
        completed = [r for r in runs if r.get("status") == "completed"
                     and (r.get("scope") or "national") == "national"]
        pool = completed or runs
        weeks = [r.get("week_start") for r in pool if r.get("week_start")]
        if not weeks:
            raise SnapshotUnavailable("완료된 주간 측정이 아직 없습니다.", code="NO_COMPLETED_RUN")
        week = max(weeks)
        self._latest = {"week": week, "at": now}
        return week

    # ----- 카테고리 key 확정 -----
    def _resolve_category_key(self, rule: dict) -> str:
        # GENRANK_CATEGORY_KEYS로 지정한 key → 규칙에 실측해 둔 key 순으로 쓴다.
        fixed = self.key_overrides.get(rule["id"]) or rule.get("key")
        if fixed:
            return str(fixed)
        body, _ = self.client.get("/categories", {"language": self.language,
                                                   "q": rule["search"], "limit": 5})

        def score(c: dict):
            kind = ((c.get("match") or {}).get("kind") or "").lower()
            s = {"exact": 3.0, "name": 2.0, "question": 1.0}.get(kind, 0.0)
            if int(c.get("brands") or 0) > 0:
                s += 0.5
            return s

        cats = sorted(body.get("categories") or [], key=lambda c: -score(c))
        if not cats or not cats[0].get("key"):
            raise GenRankError(404, "CATEGORY_NOT_FOUND",
                               "카테고리 검색 결과가 없습니다: %s" % rule["search"])
        return str(cats[0]["key"])

    def _fetch_rankings(self, key: str, week: str) -> dict:
        params = {"language": self.language, "limit": 10, "week": week}
        try:
            body, _meta = self.client.get("/categories/%s/rankings" % key, params)
            return body
        except GenRankError as exc:
            if exc.code == "WEEK_NOT_MEASURED":
                body, _meta = self.client.get("/categories/%s/rankings" % key,
                                              {"language": self.language, "limit": 10})
                body["_fell_back_to_latest"] = True
                return body
            raise

    def _fetch_category(self, cid: str, week: str) -> dict:
        rule = get_rule(cid)
        key = self.key_overrides.get(cid) or self._resolve_category_key(rule)
        rankings = self._fetch_rankings(key, week)
        matrix, _ = self.client.get("/categories/%s/matrix" % key,
                                    {"language": self.language, "limit": 15})
        history, _ = self.client.get("/categories/%s/history" % key,
                                     {"language": self.language, "weeks": 8, "top": 10})
        citations, _ = self.client.get("/categories/%s/citations" % key,
                                       {"language": self.language, "limit": 10, "urls": 2})
        cat_meta = rankings.get("category") or {}
        return {
            "id": cid,
            "label": rule["label"],
            "key": key,
            "name_ko": cat_meta.get("name_ko") or rule["label"],
            "name_en": cat_meta.get("name_en") or "",
            "week_start": rankings.get("week_start") or week,
            "previous_week": rankings.get("previous_week") or previous_week(week),
            "methodology_version": rankings.get("methodology_version") or "",
            "rankings": rankings,
            "matrix": matrix,
            "history": history,
            "citations": citations,
            "fetched_at": utc_now_iso(),
        }

    # ----- 스냅샷 -----
    def _new_snapshot(self, week: str) -> dict:
        return {
            "language": self.language,
            "week_start": week,
            "previous_week": previous_week(week),
            "built_at": None,
            "sample": self.is_sample,
            "origin": self.origin,
            "models": None,
            "categories": {},
            "errors": [],
        }

    def get_snapshot(self, force: bool = False) -> dict:
        week = self.latest_week()
        key = self._snapshot_key(week)
        cached = self.cache.read(key)
        if isinstance(cached, dict) and cached.get("week_start") == week:
            # 출처가 다른 캐시(예: 예전 버전이 같은 키에 남긴 샘플 스냅샷)는 재사용하지 않는다.
            if self._origin_of(cached) != self.origin:
                cached = None
        else:
            cached = None
        if cached is not None:
            snap = cached
        else:
            snap = self._new_snapshot(week)
        if force:
            snap["categories"] = {}
        snap.setdefault("errors", [])
        snap["errors"] = []

        if snap.get("models") is None:
            try:
                models_body, _ = self.client.get("/models", {"language": self.language})
                snap["models"] = models_body.get("models") or []
            except GenRankError as exc:
                snap["errors"].append(dict(category_id=None, **exc.to_dict()))

        changed = False
        for cid in self.category_ids:
            if cid in snap["categories"]:
                continue
            try:
                snap["categories"][cid] = self._fetch_category(cid, week)
                changed = True
            except GenRankError as exc:
                snap["errors"].append(dict(category_id=cid, label=get_rule(cid)["label"], **exc.to_dict()))
                if exc.status in (401, 403) or exc.code in ("QUOTA_EXCEEDED", "RATE_LIMITED"):
                    # 한도·인증 문제로 더 호출해도 실패하므로 남은 카테고리는 다음 요청에서 이어 받는다.
                    break
            except Exception as exc:  # 예상 못 한 응답 형태도 화면이 깨지지 않게 기록
                snap["errors"].append({"category_id": cid, "label": get_rule(cid)["label"],
                                       "status": 0, "code": "PARSE_ERROR", "message": str(exc)[:200]})

        now_iso = utc_now_iso()
        previous_checked_at = snap.get("checked_at")
        if cached is None or changed or not snap.get("built_at"):
            # 스냅샷을 새로 만든(또는 갱신한) 시각. 캐시를 그대로 재사용한 경우에는 원래 생성 시각을 유지하고
            # 마지막으로 확인한 시각은 checked_at에 따로 남긴다.
            snap["built_at"] = now_iso
            changed = True
        snap["checked_at"] = now_iso
        snap["origin"] = self.origin
        snap["sample"] = self.is_sample
        # 캐시를 그대로 재사용한 경우에도 checked_at은 저장본에 함께 갱신해 반환 객체와 저장본을 일치시킨다.
        # 같은 초 안의 반복 호출은 checked_at이 같으므로 다시 쓰지 않는다.
        if changed or cached is None or previous_checked_at != now_iso:
            self.cache.write(key, snap)
        if snap["categories"]:
            self.cache.write(self._latest_pointer_key(), {"week_start": week})

        if not snap["categories"]:
            # 이번 주를 하나도 못 받았으면 직전 주 스냅샷이라도 보여 준다.
            pointer = self.cache.read(self._latest_pointer_key()) or {}
            prev_week = pointer.get("week_start")
            if prev_week and prev_week != week:
                prev = self.cache.read(self._snapshot_key(prev_week))
                if (isinstance(prev, dict) and prev.get("categories")
                        and self._origin_of(prev) == self.origin):
                    out = dict(prev)
                    out["stale"] = True
                    out["requested_week"] = week
                    out["errors"] = snap["errors"]
                    return out
            first = snap["errors"][0] if snap["errors"] else {}
            status = int(first.get("status") or 503) if first.get("status") in (429, 503) else 503
            raise SnapshotUnavailable(
                "GenRank 스냅샷을 불러오지 못했습니다: %s" % (first.get("message") or "응답 없음"),
                code=first.get("code") or "SNAPSHOT_UNAVAILABLE",
                status=status, retry_after=first.get("retry_after"), errors=snap["errors"])
        return snap

    def peek_snapshot(self) -> dict | None:
        """API를 새로 호출하지 않고 이번 주 캐시된 스냅샷만 확인한다."""
        try:
            week = self.latest_week()
        except SnapshotUnavailable:
            return None
        snap = self.cache.read(self._snapshot_key(week))
        if (isinstance(snap, dict) and snap.get("categories")
                and self._origin_of(snap) == self.origin):
            return snap
        return None

    def snapshot_summary(self, snap: dict) -> dict:
        return {
            "week_start": snap.get("week_start"),
            "previous_week": snap.get("previous_week"),
            "built_at": snap.get("built_at"),
            "sample": bool(snap.get("sample")),
            "origin": self._origin_of(snap),
            "stale": bool(snap.get("stale")),
            "categories": [c.get("id") for c in (snap.get("categories") or {}).values()],
            "errors": snap.get("errors") or [],
        }


def load_category_key_overrides(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items() if k in RULE_BY_ID and v}
