# -*- coding: utf-8 -*-
"""JSON 파일 기반 캐시 저장소.

- GenRank API 원문 응답(ETag 포함)과 주간 스냅샷을 `cache/` 아래 JSON 파일로 저장한다.
- 저장 대상은 이 서비스가 비교에 사용한 카테고리 범위의 응답으로 한정한다(전체 지수 재배포 방지).
- API 키·Authorization 헤더·개인정보는 저장하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

_SAFE_CHARS = re.compile(r"[^a-zA-Z0-9._-]+")

# 테스트에서 격리할 수 있는 전역 기본 경로
DEFAULT_CACHE_DIR = os.environ.get("GENRANK_CACHE_DIR", "./cache")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class CacheStore:
    def __init__(self, root: str | os.PathLike | None = None):
        self.root = Path(root or DEFAULT_CACHE_DIR)
        self.root.mkdir(parents=True, exist_ok=True)

    def _file_for(self, key: str) -> Path:
        safe = _SAFE_CHARS.sub("_", key)[:70].strip("._") or "entry"
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
        return self.root / ("%s-%s.json" % (safe, digest))

    def read(self, key: str):
        path = self._file_for(key)
        if not path.exists():
            return None
        try:
            with path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return None
        if isinstance(data, dict) and "__cache_value__" in data:
            return data["__cache_value__"]
        return None

    def write(self, key: str, value) -> None:
        path = self._file_for(key)
        payload = {"key": key, "stored_at": utc_now_iso(), "__cache_value__": value}
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.remove(tmp_name)
                except OSError:
                    pass

    def delete(self, key: str) -> None:
        path = self._file_for(key)
        try:
            path.unlink()
        except FileNotFoundError:
            pass

    # ----- API 한도 상태(비밀값 없음) -----
    def read_rate_state(self) -> dict:
        data = self.read("__rate_state__")
        return data if isinstance(data, dict) else {}

    def write_rate_state(self, state: dict) -> None:
        self.write("__rate_state__", state)
