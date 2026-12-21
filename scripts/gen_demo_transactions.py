# -*- coding: utf-8 -*-
"""합성 데모 소비 내역 120건 생성기 (실제 개인 내역과 무관).

실행: python3 scripts/gen_demo_transactions.py
결과: data/demo_transactions.json
"""
from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path

SEED = 20261220
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "demo_transactions.json"

# (상호명, 건수, 최소금액, 최대금액, 고정금액 or None, 결제수단)
SPECS = [
    # 커피 전문점 30
    ("스타벅스", 4, 5800, 7200, None, "데모 신용카드"),
    ("메가커피", 12, 2000, 3500, None, "데모 체크카드"),
    ("컴포즈커피", 8, 2500, 4000, None, "데모 체크카드"),
    ("투썸플레이스", 2, 7000, 9000, None, "데모 신용카드"),
    ("이디야커피", 2, 3500, 4800, None, "데모 체크카드"),
    ("카페 온도", 2, 4500, 12000, None, "데모 카카오페이"),
    # 음식 배달·밀키트 18
    ("배달의민족", 10, 18000, 34000, None, "데모 신용카드"),
    ("쿠팡이츠", 5, 19000, 32000, None, "데모 체크카드"),
    ("요기요", 3, 17000, 28000, None, "데모 신용카드"),
    # 이커머스 19
    ("쿠팡", 9, 28000, 65000, None, "데모 신용카드"),
    ("네이버쇼핑", 4, 19000, 45000, None, "데모 카카오페이"),
    ("11번가", 3, 22000, 49000, None, "데모 체크카드"),
    ("G마켓", 3, 15000, 38000, None, "데모 체크카드"),
    # 패션·의류 25 (AI 1위 유니클로에는 쓰지 않은 샘플)
    ("무신사 스탠다드", 6, 29000, 89000, None, "데모 신용카드"),
    ("SPAO", 4, 19900, 49900, None, "데모 체크카드"),
    ("노스페이스", 3, 89000, 189000, None, "데모 신용카드"),
    ("나이키", 3, 69000, 149000, None, "데모 신용카드"),
    ("젝시믹스", 3, 39000, 79000, None, "데모 체크카드"),
    ("탑텐", 3, 9900, 29900, None, "데모 체크카드"),
    ("리바이스", 3, 59000, 119000, None, "데모 신용카드"),
    # OTT 스트리밍 9
    ("넷플릭스", 3, 13500, 13500, 13500, "데모 신용카드"),
    ("유튜브 프리미엄", 2, 14900, 14900, 14900, "데모 신용카드"),
    ("디즈니+", 2, 9900, 9900, 9900, "데모 신용카드"),
    ("티빙", 1, 7900, 7900, 7900, "데모 신용카드"),
    ("웨이브", 1, 7900, 7900, 7900, "데모 카카오페이"),
    # 통신 3
    ("KT 통신요금", 3, 55000, 55000, 55000, "데모 계좌이체"),
    # 매칭되지 않는 기타 지출 16
    ("다이소", 4, 3000, 14000, None, "데모 체크카드"),
    ("CGV", 4, 12000, 24000, None, "데모 신용카드"),
    ("교보문고", 3, 16800, 29000, None, "데모 신용카드"),
    ("올리브영", 3, 18900, 49000, None, "데모 신용카드"),
    ("엔젤스 노래방", 2, 8000, 15000, None, "데모 카카오페이"),
]

START = date(2026, 10, 1)
END = date(2026, 12, 18)  # 하루 뒤(12-19)까지 79일 범위


def main() -> None:
    rng = random.Random(SEED)
    rows = []
    for name, count, lo, hi, fixed, method in SPECS:
        for _ in range(count):
            if fixed is not None:
                amount = int(fixed)
            else:
                amount = rng.randrange(lo, hi + 1, 100)
            day_offset = rng.randint(0, (END - START).days)
            d = START + timedelta(days=day_offset)
            minute_of_day = rng.randint(7 * 60, 22 * 60 + 30)
            rows.append({
                "date": d.isoformat(),
                "time": "%02d:%02d" % (minute_of_day // 60, minute_of_day % 60),
                "name": name,
                "amount": int(amount),
                "type": "expense",
                "method": method,
                "memo": "",
            })
    rows.sort(key=lambda r: (r["date"], r["time"], r["name"]))
    items = []
    for i, r in enumerate(rows, start=1):
        r["id"] = "demo-%03d" % i
        items.append(r)
    assert len(items) == 120, len(items)
    total = sum(r["amount"] for r in items)
    payload = {
        "meta": {
            "label": "합성 데모 120건",
            "note": "실제 소비 내역이 아닌 가상의 3개월 샘플입니다. 개인정보가 포함되지 않았습니다.",
            "count": len(items),
            "currency": "KRW",
            "period": {"from": items[0]["date"], "to": items[-1]["date"]},
            "total_expense": total,
            "generated_by": "scripts/gen_demo_transactions.py (seed=%d)" % SEED,
        },
        "items": items,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote %s (%d items, total %s)" % (OUT, len(items), format(total, ",")))


if __name__ == "__main__":
    main()
