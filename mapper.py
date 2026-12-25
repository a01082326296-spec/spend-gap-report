# -*- coding: utf-8 -*-
"""소비 내역(상호명)을 GenRank 카테고리 도메인과 브랜드에 매핑하는 규칙.

- `CATEGORY_RULES`는 이 서비스가 비교할 카테고리 6종의 검색어·키워드·브랜드 별칭을 담는다.
- 실제 GenRank 카테고리 key는 언어별 인덱스마다 다를 수 있으므로, 실 API 모드에서는
  `/categories?q={search}` 검색으로 key를 확정한다(또는 환경변수 GENRANK_CATEGORY_KEYS로 고정).
- 합성 데모의 상호명과 샘플 응답의 브랜드 이름이 같은 규칙을 공유한다.
"""
from __future__ import annotations

import re

DEFAULT_CATEGORY_IDS = [
    "coffee",
    "delivery",
    "ecommerce",
    "fashion",
    "ott",
    "telecom",
]

CATEGORY_RULES = [
    {
        "id": "coffee",
        "label": "커피 전문점",
        "search": "커피",
        # 2026-12-21 실 API v2(ko)에서 확인한 카테고리 key. GENRANK_CATEGORY_KEYS로 덮어쓸 수 있다.
        "key": "products-food-coffee",
        "keywords": [
            "스타벅스", "메가커피", "컴포즈커피", "컴포즈", "투썸플레이스", "투썸",
            "이디야커피", "이디야", "커피빈", "카페", "커피",
        ],
        "brands": [
            {"slug": "starbucks", "genrank_slug": "스타벅스", "name": "스타벅스", "aliases": ["스타벅스", "starbucks"]},
            {"slug": "mega-coffee", "genrank_slug": "메가커피", "name": "메가커피", "aliases": ["메가커피", "메가엠지씨", "mega"]},
            {"slug": "compose-coffee", "genrank_slug": "컴포즈커피", "name": "컴포즈커피", "aliases": ["컴포즈커피", "컴포즈"]},
            {"slug": "twosome-place", "genrank_slug": "투썸", "name": "투썸플레이스", "aliases": ["투썸플레이스", "투썸"]},
            {"slug": "ediya-coffee", "genrank_slug": "이디야", "name": "이디야커피", "aliases": ["이디야커피", "이디야"]},
            {"slug": "coffee-bean", "genrank_slug": "커피빈-카페-체인", "name": "커피빈", "aliases": ["커피빈"]},
        ],
    },
    {
        "id": "delivery",
        "label": "음식 배달·밀키트",
        "search": "배달",
        "key": "services-food",
        "keywords": ["배달의민족", "배민", "쿠팡이츠", "요기요", "땡겨요", "위메프오", "배달특급", "배달"],
        "brands": [
            {"slug": "baemin", "genrank_slug": "배달의민족", "name": "배달의민족", "aliases": ["배달의민족", "배민"]},
            {"slug": "coupang-eats", "genrank_slug": "쿠팡이츠", "name": "쿠팡이츠", "aliases": ["쿠팡이츠"]},
            {"slug": "yogiyo", "genrank_slug": "요기요", "name": "요기요", "aliases": ["요기요"]},
            {"slug": "ttaenggyeoyo", "genrank_slug": "땡겨요", "name": "땡겨요", "aliases": ["땡겨요"]},
            {"slug": "wemake-price", "genrank_slug": "위메프오", "name": "위메프오", "aliases": ["위메프오"]},
            {"slug": "baedal-teukgeup", "genrank_slug": "배달특급", "name": "배달특급", "aliases": ["배달특급"]},
        ],
    },
    {
        "id": "ecommerce",
        "label": "이커머스·쇼핑",
        "search": "이커머스",
        "key": "software-ecommerce",
        "keywords": ["쿠팡", "네이버쇼핑", "11번가", "G마켓", "지마켓", "스마트스토어", "옥션"],
        "brands": [
            {"slug": "coupang", "genrank_slug": "쿠팡", "name": "쿠팡", "aliases": ["쿠팡"]},
            {"slug": "naver-shopping", "genrank_slug": "네이버-쇼핑", "name": "네이버쇼핑", "aliases": ["네이버쇼핑", "네이버 쇼핑"]},
            {"slug": "11st", "genrank_slug": "11번가", "name": "11번가", "aliases": ["11번가"]},
            {"slug": "gmarket", "genrank_slug": "g마켓", "name": "G마켓", "aliases": ["g마켓", "지마켓"]},
            {"slug": "smartstore", "genrank_slug": "스마트스토어", "name": "스마트스토어", "aliases": ["스마트스토어"]},
        ],
    },
    {
        # 2026-12-21 실 API 확인: GenRank의 '편의점'(services-retail-convenience) 카테고리는
        # 질문·브랜드가 0개라 순위가 없다. 실측 데이터가 풍부한 '패션 및 의류'로 대체한다.
        "id": "fashion",
        "label": "패션·의류",
        "search": "패션 및 의류",
        "key": "products-fashion",
        "keywords": ["무신사 스탠다드", "무신사", "유니클로", "SPAO", "스파오", "노스페이스",
                     "나이키", "아디다스", "젝시믹스", "안다르", "리바이스", "탑텐", "자라",
                     "ZARA", "H&M", "ABC마트", "뉴발란스", "컨버스", "패션", "의류"],
        "brands": [
            {"slug": "uniqlo", "genrank_slug": "유니클로", "name": "유니클로", "aliases": ["유니클로", "uniqlo"]},
            {"slug": "musinsa-standard", "genrank_slug": "무신사-스탠다드", "name": "무신사 스탠다드", "aliases": ["무신사 스탠다드", "무신사"]},
            {"slug": "cartier", "genrank_slug": "cartier-2", "name": "Cartier", "aliases": ["Cartier", "까르띠에"]},
            {"slug": "spao", "genrank_slug": "spao", "name": "SPAO", "aliases": ["SPAO", "스파오"]},
            {"slug": "the-north-face", "genrank_slug": "노스페이스", "name": "노스페이스", "aliases": ["노스페이스", "the north face"]},
            {"slug": "andar", "genrank_slug": "안다르", "name": "안다르", "aliases": ["안다르", "andar"]},
            {"slug": "nike", "genrank_slug": "나이키", "name": "나이키", "aliases": ["나이키", "nike"]},
            {"slug": "xexymix", "genrank_slug": "젝시믹스", "name": "젝시믹스", "aliases": ["젝시믹스", "xexymix"]},
            {"slug": "levis", "genrank_slug": "리바이스", "name": "리바이스", "aliases": ["리바이스", "levi's", "levis"]},
            {"slug": "topten", "genrank_slug": "탑텐", "name": "탑텐", "aliases": ["탑텐", "topten"]},
        ],
    },
    {
        "id": "ott",
        "label": "OTT 스트리밍",
        "search": "영상 스트리밍 앱",
        # 'OTT'로 검색하면 엉뚱한 카테고리(생수)가 잡혀 2026-12-21 실측 key를 고정한다.
        "key": "software-entertainment-videostreaming",
        "keywords": ["넷플릭스", "유튜브 프리미엄", "유튜브프리미엄", "디즈니+", "디즈니 플러스",
                     "티빙", "TVING", "웨이브", "Wavve", "쿠팡플레이", "왓챠"],
        "brands": [
            {"slug": "netflix", "genrank_slug": "넷플릭스", "name": "넷플릭스", "aliases": ["넷플릭스", "netflix"]},
            {"slug": "tving", "genrank_slug": "tving", "name": "TVING", "aliases": ["TVING", "티빙", "tving"]},
            {"slug": "disney-plus", "genrank_slug": "디즈니", "name": "디즈니+", "aliases": ["디즈니+", "디즈니 플러스", "disney+"]},
            {"slug": "coupang-play", "genrank_slug": "쿠팡플레이", "name": "쿠팡플레이", "aliases": ["쿠팡플레이"]},
            {"slug": "wavve", "genrank_slug": "wavve", "name": "Wavve", "aliases": ["Wavve", "웨이브", "wavve"]},
            {"slug": "watcha", "genrank_slug": "왓챠", "name": "왓챠", "aliases": ["왓챠", "watcha"]},
            {"slug": "youtube-premium", "genrank_slug": "유튜브-프리미엄", "name": "유튜브 프리미엄", "aliases": ["유튜브 프리미엄", "유튜브프리미엄"]},
        ],
    },
    {
        "id": "telecom",
        "label": "통신",
        "search": "통신",
        "key": "services-telecom",
        "keywords": ["SKT", "SK텔레콤", "KT", "LG U+", "LG유플러스", "통신요금", "알뜰폰"],
        "brands": [
            {"slug": "skt", "genrank_slug": "sk텔레콤", "name": "SKT", "aliases": ["SKT", "SK텔레콤"]},
            {"slug": "kt", "genrank_slug": "kt", "name": "KT", "aliases": ["KT", "케이티"]},
            {"slug": "lgu-plus", "genrank_slug": "lg-u", "name": "LG U+", "aliases": ["LG U+", "LG유플러스", "U+"]},
            {"slug": "mvno", "genrank_slug": "알뜰폰", "name": "알뜰폰", "aliases": ["알뜰폰"]},
        ],
    },
]

RULE_BY_ID = {r["id"]: r for r in CATEGORY_RULES}


def normalize_text(s: str) -> str:
    """대소문자·공백·기호 차이를 줄여 비교하기 위한 정규화."""
    if not s:
        return ""
    s = str(s).lower()
    s = re.sub(r"[\s\(\)\[\]\{\}\-_/·.,]+", "", s)
    return s


def get_rule(category_id: str) -> dict:
    rule = RULE_BY_ID.get(category_id)
    if rule is None:
        raise KeyError("unknown category id: %s" % category_id)
    return rule


_STRIP_PUNCT = set("()[]{}-_/·.,")


def _is_ascii_alnum(ch: str) -> bool:
    return len(ch) == 1 and ch.isascii() and ch.isalnum()


def _compact_positions(raw: str) -> tuple[str, list[int]]:
    """normalize_text와 같은 정규화를 하면서 원문 위치를 함께 남긴다.

    'Starbucks Gangnam'처럼 공백 뒤에 영문 지점명이 붙어도 경계 검사가
    원문의 공백을 기준으로 이뤄지도록 하기 위해서다.
    """
    chars, pos = [], []
    for i, ch in enumerate(str(raw or "")):
        for low in ch.lower():
            if low.isspace() or low in _STRIP_PUNCT:
                continue
            chars.append(low)
            pos.append(i)
    return "".join(chars), pos


def _safe_contains_compact(compact: str, pos: list[int], raw: str, needle: str) -> bool:
    """정규화 문자열에서 별칭을 찾되, ASCII 영숫자 경계를 넘는 오매칭을 거부한다.

    - 좌측 경계는 ASCII 영숫자로 시작하는 needle에만 적용한다. 'SKT 통신요금'의
      'skt'는 통과하지만 그 안의 'kt'는 앞 글자가 's'(ASCII 영숫자)라 거부되고,
      'Blacktie' 안의 'kt'도 거부된다. 반면 한글 키워드 '카페'는 '24카페', 'M카페'처럼
      ASCII 접두가 붙어도 정상 매칭한다(2026-12-22 비아 #2451 회귀 복원).
    - 우측 경계는 needle의 문자 종류와 무관하게 적용해 한글 키워드 '카페'가
      '카페24' 같은 다른 이름의 일부로 매칭되는 오분류를 막는다.
    - 원문 기준 위치(pos)로 경계를 확인하므로 'Starbucks Gangnam'의 'starbucks'는
      뒤가 공백이라 정상 통과한다.
    """
    if not compact or not needle:
        return False
    start = 0
    n = len(needle)
    while True:
        i = compact.find(needle, start)
        if i < 0:
            return False
        raw_first = pos[i]
        raw_last = pos[i + n - 1]
        left_ok = True
        if _is_ascii_alnum(needle[0]):
            j = raw_first - 1
            if j >= 0 and raw[j].isascii() and raw[j].isalnum():
                left_ok = False
        right_ok = True
        j = raw_last + 1
        if j < len(raw) and raw[j].isascii() and raw[j].isalnum():
            # 한글 키워드 '카페'가 '카페24'의 일부로 매칭되는 오분류를 막는다.
            right_ok = False
        if left_ok and right_ok:
            return True
        start = i + 1


def match_rule(merchant_name: str):
    """상호명 하나를 카테고리 규칙에 매칭한다. 매칭 없으면 None."""
    raw = str(merchant_name or "")
    compact, pos = _compact_positions(raw)
    if not compact:
        return None
    # 긴 키워드부터 확인해 '커피빈'이 '커피'보다 먼저 잡히게 한다.
    candidates = []
    for rule in CATEGORY_RULES:
        for kw in rule["keywords"]:
            nkw = normalize_text(kw)
            if nkw and _safe_contains_compact(compact, pos, raw, nkw):
                candidates.append((len(nkw), rule))
    if not candidates:
        return None
    candidates.sort(key=lambda x: -x[0])
    return candidates[0][1]


def _collect_brand_matches(value: str, rule: dict, include_slug: bool = False) -> list[tuple]:
    """한 문자열을 규칙 브랜드마다 매칭해 브랜드별 최선의 후보를 모은다.

    우선순위: 완전 일치(0) > 정규화 일치(1) > 별칭 부분 일치(2).
    같은 브랜드 안에서는 더 높은 우선순위, 부분 일치는 더 긴 별칭이 이긴다.
    """
    raw = str(value or "").strip()
    if not raw or not rule:
        return []
    raw_low = raw.casefold()
    compact, pos = _compact_positions(raw)
    if not compact:
        return []
    per_brand = {}
    for brand in rule.get("brands") or []:
        terms = []
        if include_slug and brand.get("slug"):
            terms.append(("slug", brand["slug"]))
        if brand.get("name"):
            terms.append(("name", brand["name"]))
        for alias in brand.get("aliases") or []:
            terms.append(("alias", alias))
        best = None
        for kind, term in terms:
            term_raw = str(term or "").strip()
            nterm = normalize_text(term_raw)
            if not nterm:
                continue
            if term_raw.casefold() == raw_low:
                tier = 0  # 완전 일치
            elif nterm == compact:
                tier = 1  # 정규화 일치
            elif kind != "slug" and _safe_contains_compact(compact, pos, raw, nterm):
                tier = 2  # 별칭 부분 일치(ASCII 경계 검사 포함)
            else:
                continue
            cand = (tier, -len(nterm), kind, term_raw)
            if best is None or cand < best[0]:
                best = (cand, brand, kind, term_raw)
        if best is not None:
            key = brand.get("slug") or brand.get("name") or id(brand)
            per_brand[key] = best
    return list(per_brand.values())


def _best_brand_match(value: str, rule: dict, include_slug: bool = False) -> dict:
    matches = _collect_brand_matches(value, rule, include_slug=include_slug)
    if not matches:
        return {"brand": None, "tier": None, "matched": None, "ambiguous": []}
    matches.sort(key=lambda m: (m[0][0], m[0][1],
                                str(m[1].get("slug") or m[1].get("name") or "")))
    best = matches[0]
    tied = [m for m in matches if m[0][0] == best[0][0] and m[0][1] == best[0][1]]
    if len(tied) > 1:
        # 같은 우선순위·같은 길이로 복수 브랜드가 걸리면 순서로 추측하지 않고 충돌로 처리한다.
        return {"brand": None, "tier": None, "matched": None,
                "ambiguous": [m[1].get("name") or m[1].get("slug") or "?" for m in tied]}
    return {"brand": best[1], "tier": best[0][0], "matched": best[3], "ambiguous": []}


def match_brand_detail(merchant_name: str, rule: dict) -> dict:
    """상호명 매칭 결과를 우선순위(tier)·근거·충돌 후보까지 돌려준다."""
    return _best_brand_match(merchant_name, rule, include_slug=False)


def match_brand(merchant_name: str, rule: dict):
    """상호명을 해당 카테고리의 브랜드에 매칭한다. 매칭 없거나 충돌이면 None."""
    return match_brand_detail(merchant_name, rule)["brand"]


def match_brand_name(brand_name: str, rule: dict):
    """GenRank 순위 응답의 브랜드 이름을 내 규칙의 브랜드에 맞춘다(표시 이름 매칭용).

    짧은 이름(SKT·KT)의 부분 문자열 오인을 피하기 위해 경계 검사를 적용하고,
    복수 후보가 같은 우선순위로 충돌하면 추측하지 않고 None을 돌려준다.
    """
    return match_brand_detail(brand_name, rule)["brand"]


def match_row_brand_detail(row: dict, rule: dict) -> dict:
    """GenRank 순위·이력 행(slug·name)을 규칙 브랜드 하나로 매칭한다.

    slug와 name이 서로 다른 브랜드를 가리키거나 어느 한쪽이 충돌하면 None.
    """
    if not isinstance(row, dict) or not rule:
        return {"brand": None, "tier": None, "matched": None, "ambiguous": []}
    by_slug = _best_brand_match(str(row.get("slug") or ""), rule, include_slug=True)
    by_name = _best_brand_match(str(row.get("name") or ""), rule, include_slug=False)
    ambiguous = list(dict.fromkeys((by_slug.get("ambiguous") or [])
                                   + (by_name.get("ambiguous") or [])))
    if ambiguous:
        return {"brand": None, "tier": None, "matched": None, "ambiguous": ambiguous}
    sb, nb = by_slug.get("brand"), by_name.get("brand")
    if sb is not None and nb is not None:
        if (sb.get("slug") or sb.get("name")) != (nb.get("slug") or nb.get("name")):
            return {"brand": None, "tier": None, "matched": None,
                    "ambiguous": [sb.get("name") or sb.get("slug"), nb.get("name") or nb.get("slug")]}
        # 같은 브랜드면 더 높은 우선순위(작은 tier) 근거를 쓴다.
        if (by_slug.get("tier") if by_slug.get("tier") is not None else 9) <= \
                (by_name.get("tier") if by_name.get("tier") is not None else 9):
            return by_slug
        return by_name
    pick = by_slug if sb is not None else by_name
    if pick.get("brand") is None:
        return {"brand": None, "tier": None, "matched": None, "ambiguous": []}
    return pick


def match_row_brand(row: dict, rule: dict):
    """GenRank 순위·이력 행(slug·name)을 규칙 브랜드에 매칭한다. 충돌이면 None."""
    return match_row_brand_detail(row, rule)["brand"]
