# -*- coding: utf-8 -*-
"""소비 내역 + GenRank 주간 스냅샷 → '소비 격차 리포트' 계산."""
from __future__ import annotations

import math
import re
from collections import defaultdict

from mapper import RULE_BY_ID, match_brand, match_row_brand, match_rule, normalize_text
from mock_data import SAMPLE_NOTICE

FIXED_NOTICE = "AI 추천 언급 순위이며 품질·판매 순위 아님"
ATTRIBUTION = {"label": "출처: GenRank.com", "url": "https://www.genrank.com"}
MAX_TRANSACTIONS = 2000

# 전체 AI 1위 정렬도(top1_spend ÷ weighted_expense)로 매기는 격차 등급 임계값(%)
GAP_HIGH_PCT = 15
GAP_MEDIUM_PCT = 35
# 카테고리별 '격차 큰 카테고리' 판정 임계값 — 그 카테고리 자체의 AI 1위 브랜드 지출 비중(%)
# (top1_share_pct = top1_spend ÷ my_total). 전체 격차 등급(15%·35%)과는 다른 기준이다.
CATEGORY_GAP_PCT = 20


class ValidationError(ValueError):
    def __init__(self, message: str, code: str = "INVALID_TRANSACTIONS"):
        super().__init__(message)
        self.message = message
        self.code = code


def sanitize_transactions(raw) -> tuple[list[dict], int]:
    if not isinstance(raw, list):
        raise ValidationError("transactions는 배열이어야 합니다.")
    if len(raw) > MAX_TRANSACTIONS:
        raise ValidationError("거래 내역은 최대 %d건까지 처리할 수 있습니다." % MAX_TRANSACTIONS)
    out, skipped = [], 0
    for item in raw:
        if not isinstance(item, dict):
            skipped += 1
            continue
        name = re.sub(r"\s+", " ", str(item.get("name") or "")).strip()[:80]
        try:
            amount = int(round(float(item.get("amount") or 0)))
        except (TypeError, ValueError):
            skipped += 1
            continue
        if amount <= 0 or amount > 1_000_000_000 or len(name) < 2:
            skipped += 1
            continue
        typ_raw = str(item.get("type") or "").lower()
        income = typ_raw in ("income", "수입", "입금")
        d = str(item.get("date") or "")[:10]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
            d = ""
        out.append({
            "date": d,
            "time": str(item.get("time") or "")[:5],
            "name": name,
            "amount": amount,
            "type": "income" if income else "expense",
            "method": str(item.get("method") or "")[:40],
        })
    return out, skipped


def _pct(part: int, whole: int) -> int:
    if whole <= 0:
        return 0
    return int(round(100.0 * part / whole))


def _topic(label: str) -> str:
    """'커피 전문점' → '커피 전문점은' 처럼 받침에 맞는 보조사를 붙인다."""
    if not label:
        return label
    last = label[-1]
    if "가" <= last <= "힣":
        has_batchim = (ord(last) - 0xAC00) % 28 != 0
        return label + ("은" if has_batchim else "는")
    return label + "는"


def _to_rank(value):
    """순위 값을 양의 정수로 정규화한다. 0·음수·비정상·누락은 None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 1 else None
    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer() and value >= 1:
            return int(value)
        return None
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit() and int(s) >= 1:
            return int(s)
    return None


def _to_score(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, str):
        try:
            f = float(value.strip())
        except ValueError:
            return None
        return f if math.isfinite(f) else None
    return None


def _safe_int(value, default: int = 0) -> int:
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) else default
    if isinstance(value, str):
        try:
            return int(float(value.strip()))
        except ValueError:
            return default
    return default


def _brand_sort_key(name, slug) -> tuple:
    return (normalize_text(name or "") or normalize_text(slug or ""), str(slug or "").lower())


def _sort_ranking_rows(rows: list[dict]) -> tuple[list[dict], int]:
    """결정적 정렬: rank 오름차순 → score 내림차순 → 브랜드명 사전순.

    rank가 누락·비정상인 행은 rank가 있는 행 뒤로 보내고 개수를 돌려준다.
    API가 준 원래 행 순서는 모든 기준이 같은 중복 행에만 마지막으로 쓴다.
    """
    enriched = []
    missing_rank = 0
    for idx, r in enumerate(rows):
        rank = _to_rank(r.get("rank"))
        score = _to_score(r.get("score"))
        if rank is None:
            missing_rank += 1
        enriched.append((r, rank, score, idx))
    enriched.sort(key=lambda item: (
        item[1] is None,
        item[1] if item[1] is not None else 0,
        item[2] is None,
        -(item[2] if item[2] is not None else 0.0),
        _brand_sort_key(item[0].get("name"), item[0].get("slug")),
        item[3],
    ))
    return [e[0] for e in enriched], missing_rank


def _delta(rank, previous_rank):
    r, p = _to_rank(rank), _to_rank(previous_rank)
    if r is None or p is None:
        return None
    return p - r  # 양수 = 순위 상승


def _row_matches_brand(row: dict, brand: dict, rule: dict) -> bool:
    """API 순위·이력 행과 내 규칙 브랜드가 같은 브랜드인지 판정한다.

    mapper.match_row_brand의 우선순위(slug/완전 일치 > 정규화 일치 > 별칭)와
    충돌 방어를 그대로 쓴다. 충돌·불일치면 어느 브랜드에도 귀속하지 않는다.
    """
    if not brand or not rule:
        return False
    matched = match_row_brand(row, rule)
    if not matched:
        return False
    return (matched.get("slug") or matched.get("name")) == (brand.get("slug") or brand.get("name"))


def _surface_leaders(matrix: dict) -> list[dict]:
    """표면별 최다 언급 브랜드를 고른다.

    - mentions가 모두 0이거나 셀이 비어 있는 표면은 첫 행을 1위로 쓰지 않고
      brand=None, available=False("측정된 언급 없음")으로 돌려준다.
    - 동률이면 rank가 낮은 행 → score가 높은 행 → 브랜드명 사전순으로 결정적으로 고른다.
    """
    surfaces = matrix.get("surfaces") or []
    rows = [r for r in (matrix.get("rows") or []) if isinstance(r, dict)]
    out = []
    for idx, surface in enumerate(surfaces):
        if not isinstance(surface, dict):
            surface = {}
        best_key, best_row, best_cell, best_mentions = None, None, None, 0
        max_trials, saw_cell = 0, False
        for row in rows:
            cells = row.get("cells") or []
            if idx >= len(cells) or not isinstance(cells[idx], dict):
                continue
            cell = cells[idx]
            saw_cell = True
            mentions = _safe_int(cell.get("mentions"), 0)
            trials = _safe_int(cell.get("trials"), 0)
            max_trials = max(max_trials, trials)
            if mentions <= 0:
                continue
            rank = _to_rank(row.get("rank"))
            score = _to_score(row.get("score"))
            key = (
                -mentions,
                rank is None,
                rank if rank is not None else 0,
                score is None,
                -(score if score is not None else 0.0),
                _brand_sort_key(row.get("name"), row.get("slug")),
            )
            if best_key is None or key < best_key:
                best_key = key
                best_row = row
                best_cell = cell
                best_mentions = mentions
        base = {
            "model_id": surface.get("model_id") or (best_cell or {}).get("model_id"),
            "surface": surface.get("name") or surface.get("model_id"),
            "weight": surface.get("weight"),
        }
        brand_name = (best_row or {}).get("name") or (best_row or {}).get("slug")
        if best_row is not None and best_mentions > 0 and brand_name:
            out.append({
                **base,
                "brand": brand_name,
                "slug": best_row.get("slug"),
                "mentions": best_mentions,
                "trials": _safe_int(best_cell.get("trials"), 0),
                "available": True,
                "label": brand_name,
            })
        else:
            out.append({
                **base,
                "brand": None,
                "slug": None,
                "mentions": 0,
                "trials": max_trials,
                "available": False,
                "label": "측정된 언급 없음",
                "reason": "no_mentions" if saw_cell else "empty_surface",
            })
    return out


def _history_points(history: dict, brand: dict | None, rule: dict) -> list[dict]:
    if not brand or not isinstance(history, dict) or not rule:
        return []
    for ent in history.get("entities") or []:
        if _row_matches_brand(ent, brand, rule):
            pts = []
            for p in (ent.get("points") or [])[-5:]:
                pts.append({"week_start": p.get("week_start"), "rank": p.get("rank")})
            return pts
    return []


def _top1_label(names: list[str], tied: bool) -> str:
    """1위 표시용 라벨. 공동 1위면 모든 브랜드명을 이어 붙이고 표시한다."""
    if not names:
        return ""
    if not tied:
        return names[0]
    return "·".join(names) + " (공동 1위)"


def _my_category_block(cid: str, cat: dict, txns: list[dict], rule: dict) -> dict | None:
    cat_total = sum(t["amount"] for t in txns)
    if cat_total <= 0:
        return None

    # 내 브랜드별 합계
    grouped = defaultdict(lambda: {"amount": 0, "count": 0, "brand": None, "merchants": set()})
    for t in txns:
        brand = match_brand(t["name"], rule)
        key = brand["slug"] if brand else "other:" + normalize_text(t["name"])[:20]
        grp = grouped[key]
        grp["amount"] += t["amount"]
        grp["count"] += 1
        grp["brand"] = brand
        grp["merchants"].add(t["name"])

    block_warnings = []
    rankings_body = cat.get("rankings") or {}
    all_rows = [r for r in (rankings_body.get("rankings") or []) if isinstance(r, dict)]
    rows, missing_rank_count = _sort_ranking_rows(all_rows)
    if not all_rows:
        block_warnings.append("이번 주 순위 응답이 비어 있어 AI 1위를 표시하지 않습니다.")
    elif missing_rank_count:
        block_warnings.append("순위 응답 %d건에 rank가 누락·비정상이라 점수·브랜드명 순으로 뒤에 정렬했습니다."
                              % missing_rank_count)

    def brand_display(grp):
        return grp["brand"]["name"] if grp["brand"] else sorted(grp["merchants"])[0]

    # 순위 행마다 내 브랜드 그룹 매칭을 계산하되, 같은 내 브랜드 그룹(예: KT와
    # KT M모바일 모두 kt로 매칭, 같은 slug 중복 행)은 지출을 한 번만 귀속한다.
    # 그래야 top1/top3 합계가 같은 지출을 두 번 더하지 않는다.
    ranked_entries = []  # (출력용 행 dict, 이 행에 귀속된 내 브랜드 그룹 키 목록)
    credited_keys = set()
    for r in rows:
        rank = _to_rank(r.get("rank"))
        previous_rank = _to_rank(r.get("previous_rank"))
        matched_keys = [key for key, grp in grouped.items()
                        if _row_matches_brand(r, grp["brand"], rule)]
        credit_keys = [k for k in matched_keys if k not in credited_keys]
        credited_keys.update(credit_keys)
        out_row = {
            "rank": rank,
            "name": r.get("name"),
            "slug": r.get("slug"),
            "score": r.get("score"),
            "previous_rank": previous_rank,
            "delta": _delta(rank, previous_rank),
            "is_mine": bool(credit_keys),
            "my_amount": sum(grouped[k]["amount"] for k in credit_keys),
        }
        ranked_entries.append((out_row, credit_keys))

    ranking_rows = [out for out, _ in ranked_entries[:10]]

    # AI 1위는 rank == 1인 행만 인정한다. 공동 1위가 여럿이면 전부 표시·합산하고,
    # rank 1 행이 없으면 첫 행을 1위로 올리지 않고 top1=None + 경고로 남긴다.
    rank1_entries = [e for e in ranked_entries if e[0]["rank"] == 1]
    if rank1_entries:
        top1 = dict(rank1_entries[0][0])
        top1_names = []
        seen_top1 = set()
        for e in rank1_entries:
            row = e[0]
            ident = row.get("slug") or row.get("name")
            label = row.get("name") or row.get("slug") or "?"
            if ident not in seen_top1 and label not in top1_names:
                seen_top1.add(ident)
                top1_names.append(label)
        top1_tied = len(top1_names) > 1
        top1_keys = set()
        for _, keys in rank1_entries:
            top1_keys.update(keys)
        top1_spend = sum(grouped[k]["amount"] for k in top1_keys)
    else:
        top1 = None
        top1_names = []
        top1_tied = False
        top1_spend = 0
        if all_rows:
            block_warnings.append("순위 응답에 rank 1인 행이 없어 AI 1위를 표시하지 않습니다.")
    top1_label = _top1_label(top1_names, top1_tied)

    # 상위 3개는 rank <= 3 행(공동 순위 포함)만 쓰고, 내 브랜드 단위로 중복 없이 합산한다.
    top3_keys = set()
    for out_row, keys in ranked_entries:
        if out_row["rank"] is not None and out_row["rank"] <= 3:
            top3_keys.update(keys)
    top3_spend = sum(grouped[k]["amount"] for k in top3_keys)

    my_brands = []
    for grp in sorted(grouped.values(), key=lambda g: -g["amount"]):
        brand = grp["brand"]
        matched_row = None
        for r in ranking_rows:
            if _row_matches_brand(r, brand, rule):
                matched_row = r
                break
        my_brands.append({
            "name": brand_display(grp),
            "slug": brand["slug"] if brand else None,
            # GenRank 순위·브랜드 페이지 링크에는 스냅샷 행의 slug를 우선 쓰고,
            # 상위 10행 밖 브랜드는 mapper의 실제 GenRank(ko-kr) 엔티티 slug를 쓴다.
            "ranking_slug": (matched_row.get("slug") if matched_row
                             else ((brand or {}).get("genrank_slug") or None)),
            "amount": grp["amount"],
            "count": grp["count"],
            "share_pct": _pct(grp["amount"], cat_total),
            "rank": matched_row["rank"] if matched_row else None,
            "previous_rank": matched_row["previous_rank"] if matched_row else None,
            "delta": matched_row["delta"] if matched_row else None,
            "in_ranking": bool(matched_row),
            "trend": _history_points(cat.get("history") or {}, brand, rule),
        })

    matrix = cat.get("matrix") or {}
    surface_leaders = _surface_leaders(matrix)
    if not (matrix.get("surfaces") or []):
        block_warnings.append("matrix 표면 정보가 없어 서비스별 1위를 표시하지 않습니다.")
    else:
        unavailable = [s for s in surface_leaders if not s.get("available")]
        if unavailable:
            names = ", ".join(str(s.get("surface") or s.get("model_id") or "?")
                             for s in unavailable)
            block_warnings.append("측정된 언급이 0이거나 비어 있는 표면 %d곳(%s)은 1위로 표시하지 않습니다."
                                  % (len(unavailable), names))
    distinct_leaders = []
    for s in surface_leaders:
        b = s.get("brand")
        if b and b not in distinct_leaders:
            distinct_leaders.append(b)

    citations_body = cat.get("citations") or {}
    top_domains = [{
        "domain": d.get("domain"),
        "type": d.get("type"),
        "responses": d.get("responses"),
        "questions": d.get("questions"),
        "models": d.get("models"),
    } for d in (citations_body.get("domains") or [])[:4]]

    rank_moves = [b for b in my_brands if b.get("delta") not in (None, 0)]

    # 내 지출 중 AI 상위 10개(순위 응답 행)에 오른 브랜드에 쓴 돈과 그 밖에 쓴 돈 —
    # "이 서비스 아니면 알 수 없던 사실"을 숫자로 보여 주기 위한 구분이다.
    ai_top10_spend = sum(b["amount"] for b in my_brands if b.get("in_ranking"))
    my_top_outside = bool(my_brands) and not my_brands[0].get("in_ranking")

    return {
        "id": cid,
        "label": rule["label"] or cat.get("label"),
        "category_key": cat.get("key"),
        "category_name": cat.get("name_ko") or rule["label"],
        "my_total": cat_total,
        "transaction_count": len(txns),
        "share_of_total_pct": 0,  # 호출자가 전체 지출 기준으로 채운다
        "top1": top1,
        "top1_names": top1_names,
        "top1_tied": top1_tied,
        "top1_label": top1_label,
        "top1_spend": top1_spend,
        "top1_share_pct": _pct(top1_spend, cat_total),
        "top3_spend": top3_spend,
        "top3_share_pct": _pct(top3_spend, cat_total),
        "top3_covered": bool(top3_keys),
        "ai_top10_spend": ai_top10_spend,
        "ai_top10_share_pct": _pct(ai_top10_spend, cat_total),
        "outside_top10_spend": cat_total - ai_top10_spend,
        "my_top_outside_top10": my_top_outside,
        "my_brands": my_brands,
        "my_top_brand": my_brands[0]["name"] if my_brands else None,
        "rankings": ranking_rows,
        "surface_leaders": surface_leaders,
        "distinct_surface_leaders": distinct_leaders,
        "surface_split": len(distinct_leaders) > 1,
        "citations": top_domains,
        "citations_week": citations_body.get("week_start"),
        "rank_moves": rank_moves,
        "week_start": cat.get("week_start"),
        "previous_week": cat.get("previous_week"),
        "methodology_version": cat.get("methodology_version") or "",
        "attribution": dict(ATTRIBUTION),
        "fixed_notice": FIXED_NOTICE,
        "warnings": block_warnings,
    }


def build_report(transactions, snapshot: dict) -> dict:
    clean_txns, dropped = sanitize_transactions(transactions)
    if not clean_txns:
        raise ValidationError("유효한 거래가 없습니다.", code="NO_VALID_TRANSACTIONS")
    expenses = [t for t in clean_txns if t["type"] == "expense"]
    incomes = [t for t in clean_txns if t["type"] == "income"]
    total_expense = sum(t["amount"] for t in expenses)

    cats = snapshot.get("categories") or {}
    by_cid = defaultdict(list)
    unmatched = []
    for t in expenses:
        rule = match_rule(t["name"])
        if rule is None or rule["id"] not in cats:
            if rule is None:
                unmatched.append(t)
            else:
                by_cid.setdefault(rule["id"], [])
                # 스냅샷에 없는 카테고리는 따로 집계한다.
                by_cid[rule["id"]].append(t)
            continue
        by_cid[rule["id"]].append(t)

    covered_blocks = []
    not_covered = []
    block_warnings = []
    for cid, rule in RULE_BY_ID.items():
        txns = by_cid.get(cid) or []
        if not txns:
            continue
        if cid not in cats:
            not_covered.append({
                "id": cid, "label": rule["label"],
                "amount": sum(t["amount"] for t in txns), "count": len(txns),
            })
            continue
        block = _my_category_block(cid, cats[cid], txns, rule)
        if block:
            block["share_of_total_pct"] = _pct(block["my_total"], total_expense)
            for w in block.get("warnings") or []:
                block_warnings.append("%s: %s" % (block["label"], w))
            covered_blocks.append(block)

    covered_blocks.sort(key=lambda b: -b["my_total"])

    weighted_total = sum(b["my_total"] for b in covered_blocks)
    top1_sum = sum(b["top1_spend"] for b in covered_blocks)
    top3_sum = sum(b["top3_spend"] for b in covered_blocks)
    # 정렬도·격차 등급·요약 문장 모두 같은 분모(분석 대상 카테고리 지출 = weighted_total)를 쓴다.
    top1_alignment = _pct(top1_sum, weighted_total)
    top3_alignment = _pct(top3_sum, weighted_total)
    if top1_alignment < GAP_HIGH_PCT:
        gap_level, gap_label = "high", "격차 큼"
    elif top1_alignment < GAP_MEDIUM_PCT:
        gap_level, gap_label = "medium", "격차 보통"
    else:
        gap_level, gap_label = "low", "정렬 높음"

    dates = sorted(t["date"] for t in clean_txns if t.get("date"))

    # ---- 요약(내 소비와의 격차 중심) ----
    insights = []
    match_count = 0
    gap_count = 0
    zero_top1_count = 0
    my_top_outside_count = 0
    outside_top10_spend = 0
    biggest = None
    if covered_blocks:
        insights.append(
            "분석 대상 카테고리 지출 %s원 중 AI 6곳이 1위로 꼽은 브랜드에 쓴 돈은 %s원(%d%%)입니다."
            % (format(weighted_total, ","), format(top1_sum, ","), top1_alignment)
        )
        outside_top10_spend = sum(b.get("outside_top10_spend", 0) for b in covered_blocks)
        if outside_top10_spend > 0:
            insights.append(
                "같은 분석 지출 중 AI 종합 순위 상위 10개에 없는 브랜드에 쓴 돈은 %s원(%d%%)입니다."
                % (format(outside_top10_spend, ","), _pct(outside_top10_spend, weighted_total))
            )
        zero_top1_count = sum(1 for b in covered_blocks if b.get("top1") and b.get("top1_spend", 0) == 0)
        if zero_top1_count:
            insights.append(
                "AI 1위로 꼽힌 브랜드에 이 기간 한 번도 쓰지 않은 카테고리는 %d곳 중 %d곳입니다."
                % (len(covered_blocks), zero_top1_count)
            )
        my_top_outside_count = sum(1 for b in covered_blocks if b.get("my_top_outside_top10"))
        if my_top_outside_count:
            insights.append(
                "내 최다 지출 브랜드가 AI 종합 순위 상위 10개 밖인 카테고리는 %d곳 중 %d곳입니다."
                % (len(covered_blocks), my_top_outside_count)
            )
        biggest = min(covered_blocks, key=lambda b: (b["top1_share_pct"], -b["my_total"]))
        if biggest.get("top1"):
            insights.append(
                "가장 큰 격차: %s — AI 1위 '%s'에 쓴 돈은 %s원(%d%%), 내 소비 중심은 '%s'였습니다."
                % (biggest["label"], biggest.get("top1_label") or biggest["top1"]["name"],
                   format(biggest["top1_spend"], ","), biggest["top1_share_pct"],
                   biggest.get("my_top_brand") or "-")
            )
        # 발견 문장은 '내 소비와의 격차' 중심으로만 둔다(표면별 1위 비교는 카드의 보조 정보).
        for b in covered_blocks:
            my_top = b.get("my_top_brand")
            names = b.get("top1_names") or []
            if my_top and any(normalize_text(n) == normalize_text(my_top) for n in names):
                match_count += 1
            if b["top1_share_pct"] < CATEGORY_GAP_PCT:
                gap_count += 1
        if match_count:
            insights.append(
                "AI 1위 브랜드와 내 최다 지출 브랜드가 같은 카테고리는 %d곳 중 %d곳입니다."
                % (len(covered_blocks), match_count)
            )
        else:
            insights.append(
                "AI 1위 브랜드와 내 최다 지출 브랜드가 같은 카테고리는 %d곳 중 0곳입니다."
                % len(covered_blocks)
            )
        if gap_count:
            insights.append(
                "내 소비와의 격차가 큰 카테고리(AI 1위 브랜드 지출 비중 %d%% 미만)는 %d곳 중 %d곳입니다."
                % (CATEGORY_GAP_PCT, len(covered_blocks), gap_count)
            )
        aligned = max(covered_blocks, key=lambda b: (b["top1_share_pct"], b["my_total"]))
        if aligned.get("top1"):
            insights.append(
                "가장 잘 맞는 카테고리: %s — AI 1위 '%s'에 쓴 돈은 %s원(%d%%)입니다."
                % (aligned["label"], aligned.get("top1_label") or aligned["top1"]["name"],
                   format(aligned["top1_spend"], ","), aligned["top1_share_pct"])
            )
        movers_up = sum(1 for b in covered_blocks for m in b["rank_moves"] if (m.get("delta") or 0) > 0)
        movers_down = sum(1 for b in covered_blocks for m in b["rank_moves"] if (m.get("delta") or 0) < 0)
        if movers_up or movers_down:
            insights.append(
                "이번 주 내 소비 브랜드 중 순위가 오른 브랜드 %d곳, 내린 브랜드 %d곳입니다."
                % (movers_up, movers_down)
            )
        else:
            insights.append("이번 주 내 소비 브랜드의 순위 변동은 없습니다.")
    if unmatched:
        insights.append(
            "카테고리를 찾지 못한 지출 %d건(%s원)은 따로 묶었습니다."
            % (len(unmatched), format(sum(t["amount"] for t in unmatched), ","))
        )

    unmatched_names = defaultdict(int)
    for t in unmatched:
        unmatched_names[t["name"]] += t["amount"]

    models_meta = []
    for m in snapshot.get("models") or []:
        models_meta.append({"model_id": m.get("model_id"), "name": m.get("name"),
                            "provider": m.get("provider"), "weight": m.get("weight")})

    sample = bool(snapshot.get("sample"))
    warnings = list(block_warnings)
    for e in snapshot.get("errors") or []:
        label = e.get("label") or "공통"
        msg = e.get("message") or e.get("code") or "오류"
        if e.get("retry_after"):
            msg += " (Retry-After %s초)" % e["retry_after"]
        warnings.append("%s: %s" % (label, msg))
    if snapshot.get("stale"):
        warnings.append("이번 주 데이터를 새로 받지 못해 직전 주(%s) 스냅샷을 표시합니다."
                        % snapshot.get("week_start"))

    return {
        "ok": True,
        "mode": "sample" if sample else "live",
        "sample": sample,
        "data_origin": {
            "kind": "sample_mock" if sample else "live_api",
            "label": ("합성 샘플 데이터(실측 아님)" if sample else "GenRank API v2 실측 스냅샷"),
            "week_start": snapshot.get("week_start"),
            "built_at": snapshot.get("built_at"),
            "stale": bool(snapshot.get("stale")),
        },
        "data_notice": SAMPLE_NOTICE if sample else "",
        "week_start": snapshot.get("week_start"),
        "previous_week": snapshot.get("previous_week"),
        "built_at": snapshot.get("built_at"),
        "stale": bool(snapshot.get("stale")),
        "attribution": dict(ATTRIBUTION),
        "fixed_notice": FIXED_NOTICE,
        "summary": {
            "total_expense": total_expense,
            "expense_count": len(expenses),
            "income_count": len(incomes),
            "transaction_count": len(clean_txns),
            "dropped_count": dropped,
            "period": {"from": dates[0], "to": dates[-1]} if dates else None,
            "categories_analyzed": len(covered_blocks),
            "weighted_expense": weighted_total,
            "alignment_denominator": "weighted_expense",
            "top1_spend": top1_sum,
            "top1_alignment_pct": top1_alignment,
            "top3_alignment_pct": top3_alignment,
            "gap_level": gap_level,
            "gap_label": gap_label,
            "gap_category_count": gap_count,
            "gap_category_threshold_pct": CATEGORY_GAP_PCT,
            "gap_high_threshold_pct": GAP_HIGH_PCT,
            "gap_medium_threshold_pct": GAP_MEDIUM_PCT,
        },
        "categories": covered_blocks,
        "discovery": {
            "top1_my_match_categories": match_count,
            "analyzed_categories": len(covered_blocks),
            "gap_categories": gap_count,
            "outside_top10_spend": outside_top10_spend,
            "outside_top10_pct": _pct(outside_top10_spend, weighted_total),
            "zero_top1_categories": zero_top1_count,
            "my_top_outside_top10_categories": my_top_outside_count,
            "biggest_gap_category": biggest.get("id") if biggest else None,
            "biggest_gap_label": biggest.get("label") if biggest else None,
        },
        "not_covered": not_covered,
        "unmatched": {
            "count": len(unmatched),
            "amount": sum(t["amount"] for t in unmatched),
            "top": [{"name": n, "amount": a} for n, a in
                    sorted(unmatched_names.items(), key=lambda kv: -kv[1])[:5]],
        },
        "models": models_meta,
        "insights": insights,
        "warnings": warnings,
    }
