#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""배포(또는 로컬) 주소의 /api/health를 확인하는 라이브 점검 스크립트.

예: python3 scripts/verify_live.py https://example.example.com
종료 코드 0 = 실 API·스냅샷 준비·측정 주 확인 모두 통과.
"""
import json
import sys
import urllib.request


def main() -> int:
    base = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000").rstrip("/")
    url = base + "/api/health"
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            status = resp.status
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001 - 점검 스크립트는 실패 내용을 그대로 보여 준다
        print("FAIL: %s 요청 실패: %s" % (url, exc))
        return 1

    checks = {
        "http_200": status == 200,
        "ok": data.get("ok") is True,
        "mode_live": data.get("mode") == "live",
        "sample_false": data.get("sample") is False,
        "has_api_key": data.get("has_api_key") is True,
        "snapshot_ready": data.get("snapshot_ready") is True,
        "not_stale": not data.get("stale"),
        "week_start": bool(data.get("week_start")),
        "six_categories": len(data.get("snapshot_categories") or []) == 6,
    }
    print(json.dumps({"url": url, "http_status": status, "checks": checks,
                      "week_start": data.get("week_start"),
                      "snapshot_built_at": data.get("snapshot_built_at"),
                      "snapshot_categories": data.get("snapshot_categories")},
                     ensure_ascii=False, indent=2))
    failed = [k for k, v in checks.items() if not v]
    if failed:
        print("FAIL: " + ", ".join(failed))
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
