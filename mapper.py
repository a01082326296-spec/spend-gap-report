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
            {"slug": "starbucks", "name": "스타벅스", "aliases": ["스타벅스", "starbucks"]},
            {"slug": "mega-coffee", "name": "메가커피", "aliases": ["메가커피", "메가엠지씨", "mega"]},
            {"slug": "compose-coffee", "name": "컴포즈커피", "aliases": ["컴포즈커피", "컴포즈"]},
            {"slug": "twosome-place", "name": "투썸플레이스", "aliases": ["투썸플레이스", "투썸"]},
            {"slug": "ediya-coffee", "name": "이디야커피", "aliases": ["이디야커피", "이디야"]},
            {"slug": "coffee-bean", "name": "커피빈", "aliases": ["커피빈"]},
        ],
    },
    {
        "id": "delivery",
        "label": "음식 배달·밀키트",
        "search": "배달",
        "key": "services-food",
        "keywords": ["배달의민족", "배민", "쿠팡이츠", "요기요", "땡겨요", "위메프오", "배달특급", "배달"],
        "brands": [
            {"slug": "baemin", "name": "배달의민족", "aliases": ["배달의민족", "배민"]},
            {"slug": "coupang-eats", "name": "쿠팡이츠", "aliases": ["쿠팡이츠"]},
            {"slug": "yogiyo", "name": "요기요", "aliases": ["요기요"]},
            {"slug": "ttaenggyeoyo", "name": "땡겨요", "aliases": ["땡겨요"]},
            {"slug": "wemake-price", "name": "위메프오", "aliases": ["위메프오"]},
            {"slug": "baedal-teukgeup", "name": "배달특급", "aliases": ["배달특급"]},
        ],
    },
    {
        "id": "ecommerce",
        "label": "이커머스·쇼핑",
        "search": "이커머스",
        "key": "software-ecommerce",
        "keywords": ["쿠팡", "네이버쇼핑", "11번가", "G마켓", "지마켓", "스마트스토어", "옥션"],
        "brands": [
            {"slug": "coupang", "name": "쿠팡", "aliases": ["쿠팡"]},
            {"slug": "naver-shopping", "name": "네이버쇼핑", "aliases": ["네이버쇼핑", "네이버 쇼핑"]},
            {"slug": "11st", "name": "11번가", "aliases": ["11번가"]},
            {"slug": "gmarket", "name": "G마켓", "aliases": ["g마켓", "지마켓"]},
            {"slug": "smartstore", "name": "스마트스토어", "aliases": ["스마트스토어"]},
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
            {"slug": "uniqlo", "name": "유니클로", "aliases": ["유니클로", "uniqlo"]},
            {"slug": "musinsa-standard", "name": "무신사 스탠다드", "aliases": ["무신사 스탠다드", "무신사"]},
            {"slug": "cartier", "name": "Cartier", "aliases": ["Cartier", "까르띠에"]},
            {"slug": "spao", "name": "SPAO", "aliases": ["SPAO", "스파오"]},
            {"slug": "the-north-face", "name": "노스페이스", "aliases": ["노스페이스", "the north face"]},
            {"slug": "andar", "name": "안다르", "aliases": ["안다르", "andar"]},
            {"slug": "nike", "name": "나이키", "aliases": ["나이키", "nike"]},
            {"slug": "xexymix", "name": "젝시믹스", "aliases": ["젝시믹스", "xexymix"]},
            {"slug": "levis", "name": "리바이스", "aliases": ["리바이스", "levi's", "levis"]},
            {"slug": "topten", "name": "탑텐", "aliases": ["탑텐", "topten"]},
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
            {"slug": "netflix", "name": "넷플릭스", "aliases": ["넷플릭스", "netflix"]},
            {"slug": "tving", "name": "TVING", "aliases": ["TVING", "티빙", "tving"]},
            {"slug": "disney-plus", "name": "디즈니+", "aliases": ["디즈니+", "디즈니 플러스", "disney+"]},
            {"slug": "coupang-play", "name": "쿠팡플레이", "aliases": ["쿠팡플레이"]},
            {"slug": "wavve", "name": "Wavve", "aliases": ["Wavve", "웨이브", "wavve"]},
            {"slug": "watcha", "name": "왓챠", "aliases": ["왓챠", "watcha"]},
            {"slug": "youtube-premium", "name": "유튜브 프리미엄", "aliases": ["유튜브 프리미엄", "유튜브프리미엄"]},
        ],
    },
    {
        "id": "telecom",
        "label": "통신",
        "search": "통신",
        "key": "services-telecom",
        "keywords": ["SKT", "SK텔레콤", "KT", "LG U+", "LG유플러스", "통신요금", "알뜰폰"],
        "brands": [
            {"slug": "skt", "name": "SKT", "aliases": ["SKT", "SK텔레콤"]},
            {"slug": "kt", "name": "KT", "aliases": ["KT", "케이티"]},
            {"slug": "lgu-plus", "name": "LG U+", "aliases": ["LG U+", "LG유플러스", "U+"]},
            {"slug": "mvno", "name": "알뜰폰", "aliases": ["알뜰폰"]},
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


def match_rule(merchant_name: str):
    """상호명 하나를 카테고리 규칙에 매칭한다. 매칭 없으면 None."""
    norm = normalize_text(merchant_name)
    if not norm:
        return None
    # 긴 키워드부터 확인해 '커피빈'이 '커피'보다 먼저 잡히게 한다.
    candidates = []
    for rule in CATEGORY_RULES:
        for kw in rule["keywords"]:
            nkw = normalize_text(kw)
            if nkw and nkw in norm:
                candidates.append((len(nkw), rule))
    if not candidates:
        return None
    candidates.sort(key=lambda x: -x[0])
    return candidates[0][1]


def match_brand(merchant_name: str, rule: dict):
    """상호명을 해당 카테고리의 브랜드 별칭에 매칭한다. 매칭 없으면 None."""
    norm = normalize_text(merchant_name)
    best = None
    for brand in rule.get("brands", []):
        for alias in brand.get("aliases", []):
            nalias = normalize_text(alias)
            if nalias and nalias in norm:
                if best is None or len(nalias) > best[0]:
                    best = (len(nalias), brand)
    return best[1] if best else None


def match_brand_name(brand_name: str, rule: dict):
    """GenRank 순위 응답의 브랜드 이름을 내 규칙의 브랜드에 맞춘다(표시 이름 매칭용).

    짧은 이름(SKT·KT)의 부분 문자열 오인을 피하기 위해 정확 일치와 3글자 이상 접두 일치만 본다.
    """
    norm = normalize_text(brand_name)
    if not norm:
        return None
    for brand in rule.get("brands", []):
        for name in [brand["name"]] + list(brand.get("aliases", [])):
            if normalize_text(name) == norm:
                return brand
    if len(norm) >= 3:
        for brand in rule.get("brands", []):
            for name in [brand["name"]] + list(brand.get("aliases", [])):
                nn = normalize_text(name)
                if len(nn) >= 3 and norm.startswith(nn):
                    return brand
    return None
