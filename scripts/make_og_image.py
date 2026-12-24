#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""정적 공유 그림(og-image.png, 1200×630)을 만든다.

화려한 UI 아트 없이 타이포그래피와 단색 면만 쓴 정갈한 카드 1장이다.
실행: python3 scripts/make_og_image.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "og-image.png"
W, H = 1200, 630

BOLD_CANDIDATES = [
    "/workspace/.fonts/NotoSansCJKkr-Bold.otf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Bold.ttf",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
]
REGULAR_CANDIDATES = [
    "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf",
    "/workspace/.fonts/NotoSansCJKkr-Regular.otf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
]


def _pick(candidates):
    for path in candidates:
        if Path(path).is_file():
            return path
    raise SystemExit("한글 글꼴을 찾지 못했습니다: %s" % ", ".join(candidates))


def _font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def main() -> int:
    bold = _pick(BOLD_CANDIDATES)
    regular = _pick(REGULAR_CANDIDATES)

    bg = (20, 33, 61)        # 짙은 남색 단색
    ink = (246, 244, 238)    # 따뜻한 흰색
    muted = (178, 190, 208)
    amber = (226, 176, 88)   # 단색 강조 선

    img = Image.new("RGB", (W, H), bg)
    draw = ImageDraw.Draw(img)

    margin = 84
    draw.rectangle([margin, 92, margin + 10, H - 92], fill=amber)

    f_kicker = _font(regular, 28)
    f_title = _font(bold, 86)
    f_sub = _font(regular, 34)
    f_foot = _font(regular, 24)

    x = margin + 46
    draw.text((x, 82), "소비 격차 리포트 · GenRank API v2", font=f_kicker, fill=amber)
    draw.text((x, 138), "AI가 고른 1위,", font=f_title, fill=ink)
    draw.text((x, 244), "나는 어디에 썼나", font=f_title, fill=ink)
    draw.text((x, 378), "내 소비 × GenRank 주간 AI 추천 순위", font=f_sub, fill=muted)
    draw.text((x, 428), "카테고리마다 AI 1위 브랜드와 내 지출의 격차", font=f_sub, fill=muted)
    draw.line([x, 512, W - margin, 512], fill=(64, 82, 110), width=2)
    draw.text((x, 532), "출처: GenRank.com · AI 추천 언급 순위이며 품질·판매 순위 아님",
              font=f_foot, fill=muted)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT, format="PNG", optimize=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
