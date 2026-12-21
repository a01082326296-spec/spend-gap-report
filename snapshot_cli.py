# -*- coding: utf-8 -*-
"""주간 스냅샷을 미리 받아 캐시에 저장하는 CLI.

배포 직후 첫 화면 요청이 GenRank 호출 한도(분당 10건)에 걸려 느려지지 않도록
미리 한 번 돌려 두는 용도다.

    python3 snapshot_cli.py            # 이번 주 캐시 확인(없으면 받아 옴)
    python3 snapshot_cli.py --refresh  # 이번 주 스냅샷 다시 받기
"""
from __future__ import annotations

import json
import sys

from app import create_app


def main() -> int:
    force = "--refresh" in sys.argv[1:]
    app = create_app()
    ext = app.extensions["genrank"]
    service = ext["service"]
    try:
        snap = service.get_snapshot(force=force)
    except Exception as exc:  # CLI는 오류 내용을 그대로 보여 준다
        print("failed:", exc)
        return 1
    summary = service.snapshot_summary(snap)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
