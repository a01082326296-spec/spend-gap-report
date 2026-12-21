# -*- coding: utf-8 -*-
"""GenRank.com API v2 서버 프록시 클라이언트.

- 키는 환경변수(GENRANK_API_KEY)로만 받는다. 이 모듈은 키를 로그·캐시·응답에 남기지 않는다.
- 모든 라우트는 GET, `Authorization: Bearer <key>`, 데이터 라우트에는 `language=ko|en`이 필수다.
- 응답의 ETag를 저장해 두고 `If-None-Match`로 304를 받으면 저장된 본문을 재사용한다.
- 429(Retry-After)·404(WEEK_NOT_MEASURED)·503(X-GenRank-Stale)을 구분해 호출자가 화면에 알릴 수 있게 한다.
"""
from __future__ import annotations

import time
from typing import Any, Optional

import requests

from cache_store import CacheStore, utc_now_iso


class GenRankError(Exception):
    """GenRank API v2 오류 응답 또는 네트워크 오류."""

    def __init__(self, status: int, code: str, message: str = "",
                 retry_after: Optional[int] = None, path: str = ""):
        super().__init__(message or code)
        self.status = int(status)
        self.code = code or ("HTTP_%d" % status)
        self.message = message or ""
        self.retry_after = retry_after
        self.path = path

    def to_dict(self) -> dict:
        data = {"status": self.status, "code": self.code, "message": self.message}
        if self.retry_after is not None:
            data["retry_after"] = self.retry_after
        return data


class GenRankClient:
    is_mock = False

    def __init__(self, api_key: str, base_url: str = "https://www.genrank.com/api/v2",
                 language: str = "ko", cache: Optional[CacheStore] = None,
                 timeout: float = 15.0, session: Any = None):
        if not api_key or not str(api_key).strip():
            raise ValueError("GENRANK_API_KEY is empty")
        self._api_key = str(api_key).strip()
        self.base_url = (base_url or "https://www.genrank.com/api/v2").rstrip("/")
        self.language = language or "ko"
        self.cache = cache
        self.timeout = timeout
        self.session = session or requests.Session()

    # ---- 내부 도우미 ----
    def __repr__(self) -> str:  # 키가 repr에 드러나지 않도록 고정 문자열
        return "<GenRankClient base=%s language=%s mock=False>" % (self.base_url, self.language)

    @staticmethod
    def _cache_key(path: str, params: dict) -> str:
        items = sorted((str(k), str(v)) for k, v in (params or {}).items() if v is not None)
        qs = "&".join("%s=%s" % (k, v) for k, v in items)
        return "api:%s?%s" % (path, qs)

    @staticmethod
    def _int_or_none(value) -> Optional[int]:
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return None

    def _record_rate_headers(self, headers) -> None:
        if self.cache is None or headers is None:
            return
        try:
            state = self.cache.read_rate_state()
            mapping = {
                "header_limit_minute": "X-RateLimit-Limit",
                "header_remaining_minute": "X-RateLimit-Remaining",
                "header_reset_epoch": "X-RateLimit-Reset",
                "header_quota_daily_limit": "X-Quota-Limit",
                "header_quota_daily_remaining": "X-Quota-Remaining",
                "header_quota_month_limit": "X-Quota-Month-Limit",
                "header_quota_month_remaining": "X-Quota-Month-Remaining",
            }
            changed = False
            for key, header in mapping.items():
                val = self._int_or_none(headers.get(header))
                if val is not None:
                    state[key] = val
                    changed = True
            if changed:
                state["updated_at"] = utc_now_iso()
                self.cache.write_rate_state(state)
        except Exception:
            # 한도 헤더 기록 실패가 본 요청을 막지 않는다.
            pass

    # ---- 공개 API ----
    def get(self, path: str, params: Optional[dict] = None, use_etag: bool = True):
        """GET 한 번. 반환: (body, meta). 실패 시 GenRankError."""
        if not path.startswith("/"):
            raise ValueError("path must start with '/'")
        q = dict(params or {})
        if self.language and "language" not in q:
            q["language"] = self.language
        cache_key = self._cache_key(path, q)
        cached = self.cache.read(cache_key) if self.cache is not None else None

        headers = {
            "Authorization": "Bearer " + self._api_key,
            "Accept": "application/json",
            "User-Agent": "spend-gap-report/0.1 (GenRank API v2 client)",
        }
        if use_etag and isinstance(cached, dict) and cached.get("etag"):
            headers["If-None-Match"] = cached["etag"]

        url = self.base_url + path
        try:
            resp = self.session.get(url, params=q, headers=headers, timeout=self.timeout)
        except requests.RequestException as exc:
            raise GenRankError(0, "NETWORK_ERROR", str(exc)[:200], path=path)

        self._record_rate_headers(resp.headers)

        status = int(resp.status_code)
        if status == 304 and isinstance(cached, dict):
            return cached.get("body"), {
                "from_cache": True,
                "not_modified": True,
                "etag": cached.get("etag"),
                "stale_since": None,
            }

        if status >= 400:
            code, message = None, ""
            try:
                data = resp.json()
                code = data.get("code")
                message = data.get("error") or data.get("message") or ""
            except Exception:
                message = (resp.text or "")[:200]
            retry_after = self._int_or_none(resp.headers.get("Retry-After"))
            raise GenRankError(status, code or ("HTTP_%d" % status), message,
                               retry_after=retry_after, path=path)

        try:
            body = resp.json()
        except ValueError:
            raise GenRankError(502, "BAD_JSON", "GenRank response was not JSON", path=path)

        meta = {
            "from_cache": False,
            "not_modified": False,
            "etag": resp.headers.get("ETag"),
            "stale_since": resp.headers.get("X-GenRank-Stale"),
        }
        if self.cache is not None:
            try:
                self.cache.write(cache_key, {
                    "etag": resp.headers.get("ETag"),
                    "stored_at": utc_now_iso(),
                    "body": body,
                })
            except Exception:
                pass
        return body, meta


def request_summary(headers) -> dict:
    """진단 화면에 보여 줄 한도 상태(비밀값 없음)."""
    out = {}
    for name in ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-Quota-Remaining",
                 "X-Quota-Month-Remaining", "Retry-After", "X-GenRank-Stale"):
        if headers is not None and headers.get(name) is not None:
            out[name] = headers.get(name)
    return out
