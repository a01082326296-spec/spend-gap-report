# -*- coding: utf-8 -*-
"""소비 내역 + GenRank 주간 스냅샷 → '소비 격차 리포트' 계산."""
from __future__ import annotations

import re
from collections import defaultdict

from mapper import RULE_BY_ID, match_brand, match_brand_name, match_rule, normalize_text
from mock_data import SAMPLE_NOTICE

FIXED_NOTICE = "AI 추천 언급 순위이며 품질·판매 순위 아님"
ATTRIBUTION = {"label": "출처: GenRank.com", "url": "https://www.genrank.com"}
MAX_TRANSACTIONS = 2000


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


def _delta(rank, previous_rank):
    try:
        if rank is None or previous_rank is None:
            return None
        return int(previous_rank) - int(rank)  # 양수 = 순위 상승
    except (TypeError, ValueError):
        return None


def _brand_alias_set(brand: dict) -> set[str]:
    names = {brand.get("name")}
    for alias in brand.get("aliases") or []:
        names.add(alias)
    return {normalize_text(n) for n in names if normalize_text(n)}


def _row_matches_brand(row: dict, brand: dict) -> bool:
    """API 순위 행과 내 규칙 브랜드가 같은 브랜드인지 판정한다.

    짧은 이름의 부분 문자열(SKT ↔ KT)을 같은 브랜드로 오인하지 않도록
    slug 일치 또는 별칭 정확 일치를 기본으로 하고, 3글자 이상만 접두 일치를 허용한다.
    """
    if not brand:
        return False
    rslug = (row.get("slug") or "").strip().lower()
    bslug = (brand.get("slug") or "").strip().lower()
    if rslug and bslug and rslug == bslug:
        return True
    rname = normalize_text(row.get("name") or "")
    aliases = _brand_alias_set(brand)
    if not rname or not aliases:
        return False
    if rname in aliases:
        return True
    for alias in aliases:
        if len(alias) >= 3 and len(rname) >= 3 and (rname.startswith(alias) or alias.startswith(rname)):
            return True
    return False


def _surface_leaders(matrix: dict) -> list[dict]:
    surfaces = matrix.get("surfaces") or []
    rows = matrix.get("rows") or []
    out = []
    for idx, surface in enumerate(surfaces):
        best_key, best_val = None, None
        for row in rows:
            cells = row.get("cells") or []
            if idx >= len(cells):
                continue
            cell = cells[idx]
            mentions = int(cell.get("mentions") or 0)
            rank = row.get("rank")
            key = (mentions, -(rank if isinstance(rank, int) else 999))
            if best_key is None or key > best_key:
                best_key = key
                best_val = {
                    "model_id": cell.get("model_id") or surface.get("model_id"),
                    "surface": surface.get("name") or surface.get("model_id"),
                    "weight": surface.get("weight"),
                    "brand": row.get("name"),
                    "slug": row.get("slug"),
                    "mentions": mentions,
                    "trials": int(cell.get("trials") or 0),
                }
        if best_val is not None:
            out.append(best_val)
    return out


def _history_points(history: dict, brand: dict | None) -> list[dict]:
    if not brand or not isinstance(history, dict):
        return []
    for ent in history.get("entities") or []:
        if _row_matches_brand(ent, brand):
            pts = []
            for p in (ent.get("points") or [])[-5:]:
                pts.append({"week_start": p.get("week_start"), "rank": p.get("rank")})
            return pts
    return []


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

    rankings_body = cat.get("rankings") or {}
    rows = [r for r in (rankings_body.get("rankings") or []) if isinstance(r, dict)]
    rows.sort(key=lambda r: (r.get("rank") if isinstance(r.get("rank"), int) else 999))

    def brand_display(grp):
        return grp["brand"]["name"] if grp["brand"] else sorted(grp["merchants"])[0]

    ranking_rows = []
    for r in rows[:10]:
        mine = False
        my_amount = 0
        for grp in grouped.values():
            if _row_matches_brand(r, grp["brand"]):
                mine = True
                my_amount += grp["amount"]
        ranking_rows.append({
            "rank": r.get("rank"),
            "name": r.get("name"),
            "slug": r.get("slug"),
            "score": r.get("score"),
            "previous_rank": r.get("previous_rank"),
            "delta": _delta(r.get("rank"), r.get("previous_rank")),
            "is_mine": mine,
            "my_amount": my_amount,
        })

    top1 = ranking_rows[0] if ranking_rows else None
    top1_spend = 0
    if top1:
        for grp in grouped.values():
            if _row_matches_brand({"slug": top1["slug"], "name": top1["name"]}, grp["brand"]):
                top1_spend += grp["amount"]
    top3_spend = sum(r["my_amount"] for r in ranking_rows[:3])

    my_brands = []
    for grp in sorted(grouped.values(), key=lambda g: -g["amount"]):
        brand = grp["brand"]
        matched_row = None
        for r in ranking_rows:
            if _row_matches_brand(r, brand):
                matched_row = r
                break
        my_brands.append({
            "name": brand_display(grp),
            "slug": brand["slug"] if brand else None,
            "amount": grp["amount"],
            "count": grp["count"],
            "share_pct": _pct(grp["amount"], cat_total),
            "rank": matched_row["rank"] if matched_row else None,
            "previous_rank": matched_row["previous_rank"] if matched_row else None,
            "delta": matched_row["delta"] if matched_row else None,
            "in_ranking": bool(matched_row),
            "trend": _history_points(cat.get("history") or {}, brand),
        })

    surface_leaders = _surface_leaders(cat.get("matrix") or {})
    distinct_leaders = []
    for s in surface_leaders:
        if s["brand"] not in distinct_leaders:
            distinct_leaders.append(s["brand"])

    citations_body = cat.get("citations") or {}
    top_domains = [{
        "domain": d.get("domain"),
        "type": d.get("type"),
        "responses": d.get("responses"),
        "questions": d.get("questions"),
        "models": d.get("models"),
    } for d in (citations_body.get("domains") or [])[:4]]

    rank_moves = [b for b in my_brands if b.get("delta") not in (None, 0)]

    return {
        "id": cid,
        "label": rule["label"] or cat.get("label"),
        "category_key": cat.get("key"),
        "category_name": cat.get("name_ko") or rule["label"],
        "my_total": cat_total,
        "transaction_count": len(txns),
        "share_of_total_pct": 0,  # 호출자가 전체 지출 기준으로 채운다
        "top1": top1,
        "top1_spend": top1_spend,
        "top1_share_pct": _pct(top1_spend, cat_total),
        "top3_spend": top3_spend,
        "top3_share_pct": _pct(top3_spend, cat_total),
        "top3_covered": any(b["in_ranking"] and b["rank"] is not None and b["rank"] <= 3
                            for b in my_brands),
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
            covered_blocks.append(block)

    covered_blocks.sort(key=lambda b: -b["my_total"])

    weighted_total = sum(b["my_total"] for b in covered_blocks)
    top1_sum = sum(b["top1_spend"] for b in covered_blocks)
    top3_sum = sum(b["top3_spend"] for b in covered_blocks)
    top1_alignment = _pct(top1_sum, weighted_total)
    top3_alignment = _pct(top3_sum, weighted_total)
    if top1_alignment < 15:
        gap_level, gap_label = "high", "격차 큼"
    elif top1_alignment < 35:
        gap_level, gap_label = "medium", "격차 보통"
    else:
        gap_level, gap_label = "low", "정렬 높음"

    dates = sorted(t["date"] for t in clean_txns if t.get("date"))

    # ---- 3줄 요약 ----
    insights = []
    if covered_blocks:
        insights.append(
            "분석한 지출 %s원 중 AI 6곳이 1위로 꼽은 브랜드에 쓴 돈은 %s원(%d%%)입니다."
            % (format(total_expense, ","), format(top1_sum, ","), top1_alignment)
        )
        biggest = min(covered_blocks, key=lambda b: (b["top1_share_pct"], -b["my_total"]))
        if biggest.get("top1"):
            insights.append(
                "가장 큰 격차: %s — AI 1위 '%s'에 쓴 돈은 %s원(%d%%), 내 소비 중심은 '%s'였습니다."
                % (biggest["label"], biggest["top1"]["name"], format(biggest["top1_spend"], ","),
                   biggest["top1_share_pct"], biggest.get("my_top_brand") or "-")
            )
        split_cats = [b for b in covered_blocks if b["surface_split"]]
        if split_cats:
            b = split_cats[0]
            parts = []
            for s in b["surface_leaders"][:6]:
                parts.append("%s→%s" % (s["surface"], s["brand"]))
            insights.append(
                "%s AI 서비스별 1위가 %d갈래로 갈렸습니다: %s"
                % (_topic(b["label"]), len(b["distinct_surface_leaders"]), ", ".join(parts))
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
    warnings = []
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
            "top1_spend": top1_sum,
            "top1_alignment_pct": top1_alignment,
            "top3_alignment_pct": top3_alignment,
            "gap_level": gap_level,
            "gap_label": gap_label,
            "gap_category_count": sum(1 for b in covered_blocks if b["top1_share_pct"] < 20),
        },
        "categories": covered_blocks,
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
