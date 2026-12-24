#!/usr/bin/env bash
# 배포 전 프리웜 — 첫 방문 때 26회 호출로 429(분당 한도)가 나지 않게 미리 받아 둔다.
# 사용법:
#   GENRANK_API_KEY=... bash scripts/prewarm.sh            # 로컬 캐시(cache/) 채우기
#   GENRANK_API_KEY=... bash scripts/prewarm.sh https://배포주소   # 배포본 /api/snapshot?refresh=1 호출
set -euo pipefail
cd "$(dirname "$0")/.."

python3 snapshot_cli.py --refresh

if [ "${1:-}" != "" ]; then
  BASE="${1%/}"
  echo "[prewarm] $BASE/api/snapshot?refresh=1 호출"
  curl -fsS "$BASE/api/snapshot?refresh=1" > /dev/null
  python3 scripts/verify_live.py "$BASE"
fi
