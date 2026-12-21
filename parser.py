# -*- coding: utf-8 -*-
"""소비 CSV·TSV·문자(카드 승인 알림) 파서.

- 입력은 요청 안에서만 처리하고 어디에도 저장하지 않는다.
- 표(헤더가 있는 CSV/TSV)를 먼저 시도하고, 실패하면 줄 기반(문자·복사한 텍스트)으로 읽는다.
- 취소·입금 줄은 지출 합계에서 제외하고 건너뛴 수를 함께 돌려준다.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime

MAX_ITEMS = 2000
MAX_TEXT_LEN = 80000

DATE_KEYS = ("일자", "날짜", "거래일", "거래일시", "이용일", "이용일시", "승인일", "승인일시",
             "사용일", "사용일시", "date", "datetime", "dt", "거래날짜")
NAME_KEYS = ("가맹점명", "가맹점", "상호명", "상호", "사용처", "내용", "적요", "거래처",
             "merchant", "name", "description")
AMOUNT_KEYS = ("승인금액", "거래금액", "사용금액", "이용금액", "결제금액", "금액", "출금액",
               "출금", "amount", "price")
TYPE_KEYS = ("구분", "유형", "입출금", "거래구분", "type")
METHOD_KEYS = ("결제수단", "카드명", "카드", "method", "payment")

INCOME_HINTS = ("입금", "급여", "월급", "원고료", "환급", "수입", "정산")

_FULL_DATE_RES = [
    re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?"),
    re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)"),
]
_MD_DATE_RE = re.compile(r"(?<![\d./\-])(\d{1,2})\s*[./]\s*(\d{1,2})(?![\d.])")
_TIME_RE = re.compile(r"(?<!\d)(\d{1,2}):(\d{2})(?::\d{2})?(?!\d)")
_AMOUNT_RE = re.compile(r"(?<![\d,.:\-])([+\-]?)\s?(?:₩|￦)?\s?(\d{1,3}(?:,\d{3})+|\d{3,9})\s?(원)?")
_NOISE_RE = re.compile(
    r"\[?Web발신\]?|\[?웹발신\]?|일시불|할부\S*|승인취소|승인\S*|취소\S*|입금\S*|출금\S*|"
    r"잔액\S*|누적\S*|매출\S*|포인트\S*|적립\S*|결제\S*|이용\S*|거래\S*|고객\S*|님|감사합니다|"
    r"체크\S*|신용\S*|데모\S*카드|\(주\)|㈜|[\\(\[][\s\d]{3,4}[\\)\]]",
    re.I,
)


def decode_text(data: bytes) -> str:
    if data[:3] == b"\xef\xbb\xbf":
        return data.decode("utf-8-sig", "replace")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return data.decode("utf-16", "replace")
        except Exception:
            pass
    for enc in ("utf-8", "cp949", "euc-kr"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", "replace")


def clean_text(s) -> str:
    if s is None:
        return ""
    return re.sub(r"\s+", " ", str(s).replace("\xa0", " ").replace("\u200b", "")).strip()


def parse_amount(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(round(value))
    s = clean_text(value)
    if not s:
        return None
    neg = s.startswith("-") or s.startswith("(") or "▲" in s or "△" in s
    digits = re.sub(r"[^0-9.]", "", s)
    if not digits or digits == ".":
        return None
    try:
        n = int(round(float(digits)))
    except Exception:
        return None
    return -n if neg and n > 0 else n


def parse_date_token(text: str, ref: date | None = None):
    """'2026-12-18 09:10', '12/18', '12월 18일' → ('YYYY-MM-DD', 'HH:MM' or '')."""
    if not text:
        return None
    ref = ref or date.today()
    txt = clean_text(text)
    ymd = None
    for rx in _FULL_DATE_RES:
        m = rx.search(txt)
        if m:
            try:
                ymd = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                break
            except ValueError:
                continue
    if ymd is None:
        m = _MD_DATE_RE.search(txt)
        if m:
            try:
                ymd = date(ref.year, int(m.group(1)), int(m.group(2)))
            except ValueError:
                ymd = None
    if ymd is None:
        return None
    tm = _TIME_RE.search(txt)
    hhmm = ""
    if tm:
        h, mi = int(tm.group(1)), int(tm.group(2))
        if 0 <= h < 24 and 0 <= mi < 60:
            hhmm = "%02d:%02d" % (h, mi)
    return ymd.isoformat(), hhmm


def _norm_header(h: str) -> str:
    return re.sub(r"[\s_\-.]+", "", (h or "").lower())


def map_header(row: list[str]) -> dict:
    mapping = {}
    for idx, cell in enumerate(row):
        h = _norm_header(cell)
        if not h:
            continue
        for field, keys in (("date", DATE_KEYS), ("name", NAME_KEYS),
                            ("amount", AMOUNT_KEYS), ("type", TYPE_KEYS), ("method", METHOD_KEYS)):
            if field in mapping:
                continue
            if any(_norm_header(k) == h or (len(_norm_header(k)) >= 3 and _norm_header(k) in h)
                   for k in keys):
                mapping[field] = idx
                break
    return mapping


def _sniff_delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:15])
    counts = {d: sample.count(d) for d in (",", "\t", ";", "|")}
    best = max(counts.items(), key=lambda kv: kv[1])
    return best[0] if best[1] > 0 else ","


def _read_table(text: str) -> list[list[str]]:
    delim = _sniff_delimiter(text)
    rows = []
    try:
        reader = csv.reader(io.StringIO(text), delimiter=delim)
        for i, r in enumerate(reader):
            if i > 4000:
                break
            rows.append([clean_text(c) for c in r])
    except Exception:
        for line in text.splitlines()[:4000]:
            rows.append([clean_text(c) for c in line.split(delim)])
    return rows


def parse_table(text: str, ref: date | None = None):
    """헤더가 있는 표를 거래 목록으로. 헤더를 못 찾으면 None."""
    rows = _read_table(text)
    header_idx, mapping = None, None
    for i, row in enumerate(rows[:12]):
        m = map_header(row)
        if "date" in m and "amount" in m and ("name" in m or len(row) >= 3):
            header_idx, mapping = i, m
            break
    if header_idx is None:
        return None

    default_type_col = mapping.get("type")
    default_name_col = mapping.get("name")
    if default_name_col is None:
        used = set(mapping.values())
        for idx in range(len(rows[header_idx])):
            if idx not in used:
                default_name_col = idx
                break

    items, skipped = [], 0
    for row in rows[header_idx + 1:]:
        if not row or all(not c for c in row):
            continue
        if len(items) >= MAX_ITEMS:
            break

        def cell(idx):
            return row[idx] if idx is not None and idx < len(row) else ""

        dparsed = parse_date_token(cell(mapping.get("date")), ref)
        amt = parse_amount(cell(mapping.get("amount")))
        name = clean_text(cell(default_name_col))[:80]
        type_cell = cell(default_type_col)
        if not dparsed or amt is None or amt == 0 or len(name) < 2:
            skipped += 1
            continue
        type_text = (type_cell or "").lower()
        is_income = amt < 0 or any(w in type_text for w in ("수입", "입금", "income")) or \
            (default_type_col is None and any(w in name for w in INCOME_HINTS))
        items.append({
            "id": "p-%03d" % (len(items) + 1),
            "date": dparsed[0], "time": dparsed[1], "name": name,
            "amount": abs(int(amt)),
            "type": "income" if is_income else "expense",
            "method": clean_text(cell(mapping.get("method")))[:40],
            "memo": "",
        })
    return items, skipped


def _strip_spans(txt: str, spans: list[tuple[int, int]]) -> str:
    if not spans:
        return txt
    out, last = [], 0
    for a, b in sorted(spans):
        if a < last:
            continue
        out.append(txt[last:a])
        out.append(" ")
        last = b
    out.append(txt[last:])
    return "".join(out)


def _find_amount(txt: str, spans: list[tuple[int, int]]):
    best = None
    for m in _AMOUNT_RE.finditer(txt):
        a, b = m.start(), m.end()
        if any(not (b <= s or a >= e) for s, e in spans):
            continue
        raw = m.group(2).replace(",", "")
        try:
            val = int(raw)
        except ValueError:
            continue
        if val <= 0:
            continue
        has_won, has_comma = bool(m.group(3)), "," in m.group(2)
        if not has_won and not has_comma and len(raw) < 4:
            continue
        if a > 0 and txt[a - 1] in "-:":
            continue
        before = txt[max(0, a - 6):a]
        if any(h in before for h in ("잔액", "한도", "누적", "승인번호", "가맹점번호")):
            continue
        score = (3 if has_won else 0) + (2 if has_comma else 0) + (1 if val >= 1000 else 0)
        if best is None or score > best[0]:
            best = (score, a, b, val)
    if best is None:
        return None
    return best[1], best[2], best[3]


def parse_lines(text: str, ref: date | None = None):
    """카드 승인 문자·줄 단위 텍스트 → 거래 목록."""
    items, skipped = [], 0
    seen = set()
    for raw_line in (text or "").splitlines():
        line = clean_text(raw_line)
        if len(line) < 6:
            continue
        if len(items) >= MAX_ITEMS:
            break
        if "취소" in line:
            skipped += 1
            continue

        date_spans = []
        dparsed = None
        for rx in _FULL_DATE_RES + [_MD_DATE_RE]:
            m = rx.search(line)
            if m:
                dparsed = parse_date_token(line[m.start():m.start() + 30], ref)
                if dparsed:
                    break
        if not dparsed:
            skipped += 1
            continue
        for rx in _FULL_DATE_RES + [_MD_DATE_RE, _TIME_RE]:
            for m in rx.finditer(line):
                date_spans.append((m.start(), m.end()))

        amt = _find_amount(line, date_spans)
        if amt is None:
            skipped += 1
            continue
        a0, a1, value = amt

        rest = _strip_spans(line, date_spans + [(a0, a1)])
        rest = re.sub(r"\[[^\]]{1,30}\]", " ", rest)
        rest = _NOISE_RE.sub(" ", rest)
        rest = re.sub(r"[0-9]{3,}", " ", rest)
        rest = re.sub(r"[\|\[\]{}<>~`!@#$%^&*_=+\\/;:\"']", " ", rest)
        tokens = [t for t in rest.split(" ") if len(t) >= 2 and not re.fullmatch(r"[\-\d,.:]+", t)]
        name = " ".join(tokens)[:80].strip(" -,·•:")
        if len(name) < 2:
            skipped += 1
            continue
        if "입금" in line and "출금" not in line:
            skipped += 1
            continue

        key = (dparsed[0], dparsed[1], name, value)
        if key in seen:
            skipped += 1
            continue
        seen.add(key)
        items.append({
            "id": "p-%03d" % (len(items) + 1),
            "date": dparsed[0], "time": dparsed[1], "name": name,
            "amount": value, "type": "expense", "method": "", "memo": "",
        })
    return items, skipped


def parse_consumption_text(text: str, ref: date | None = None):
    """문자열 하나를 파싱해 (items, info)를 돌려준다."""
    ref = ref or date.today()
    txt = (text or "")[:MAX_TEXT_LEN].replace("\r\n", "\n").replace("\r", "\n")
    if not txt.strip():
        return [], {"format": "empty", "count": 0, "skipped": 0, "expense_total": 0}
    table = None
    first_lines = txt.splitlines()[:5]
    looks_tabular = any(l.count(",") >= 2 or l.count("\t") >= 2 or l.count(";") >= 2 or l.count("|") >= 2
                        for l in first_lines)
    if looks_tabular:
        table = parse_table(txt, ref)
    if table is not None and table[0]:
        items, skipped = table
        fmt = "table"
    else:
        items, skipped = parse_lines(txt, ref)
        fmt = "lines"
    return items, _info(items, skipped, fmt)


def parse_consumption_bytes(data: bytes, filename: str = "", ref: date | None = None):
    return parse_consumption_text(decode_text(data), ref=ref)


def _info(items: list[dict], skipped: int, fmt: str) -> dict:
    expenses = [i for i in items if i.get("type") != "income" and i.get("amount", 0) > 0]
    total = sum(int(i["amount"]) for i in expenses)
    dates = sorted(i["date"] for i in items if i.get("date"))
    return {
        "format": fmt,
        "count": len(items),
        "expense_count": len(expenses),
        "skipped": skipped,
        "expense_total": total,
        "period": {"from": dates[0], "to": dates[-1]} if dates else None,
    }


SAMPLE_SMS = """[Web발신] [데모카드] 12/16 12:11 (일시불) 이마트 128,400원
[Web발신] [데모카드] 12/16 18:47 (일시불) 이마트 128,400원
[Web발신] [데모카드] 12/17 19:00 (일시불) 스시집 25,000원
[Web발신] [데모카드] 12/18 09:10 (일시불) 카페 온도 4,500원
[Web발신] [데모카드] 12/18 10:00 승인취소 스시집 25,000원
"""

CSV_TEMPLATE = """날짜,가맹점,금액,결제수단
2026-12-16,스타벅스,6100,데모 카드
2026-12-16,CU,4800,데모 카드
2026-12-17,배달의민족,23500,데모 카드
2026-12-18,GS25,3200,데모 카드
"""
