# -*- coding: utf-8 -*-
from datetime import date

import parser as p

REF = date(2026, 12, 20)


def test_csv_with_korean_headers_is_parsed():
    text = "날짜,가맹점,금액,결제수단\n" \
           "2026-12-16,스타벅스,\"6,100\",데모 카드\n" \
           "2026-12-16,CU,4800,데모 카드\n" \
           "2026-12-17,배달의민족,23500,데모 카드\n"
    items, info = p.parse_consumption_text(text, ref=REF)
    assert info["format"] == "table"
    assert info["count"] == 3
    assert [i["name"] for i in items] == ["스타벅스", "CU", "배달의민족"]
    assert items[0]["amount"] == 6100
    assert items[0]["date"] == "2026-12-16"
    assert all(i["type"] == "expense" for i in items)
    assert info["expense_total"] == 6100 + 4800 + 23500


def test_csv_negative_or_income_rows_are_marked_income():
    text = "거래일,적요,출금,구분\n" \
           "2026-12-10,월급,2850000,입금\n" \
           "2026-12-11,이마트,86400,출금\n" \
           "2026-12-12,환불,-5000,출금\n"
    items, info = p.parse_consumption_text(text, ref=REF)
    kinds = {i["name"]: i["type"] for i in items}
    assert kinds["월급"] == "income"
    assert kinds["이마트"] == "expense"
    assert kinds["환불"] == "income"
    assert info["expense_count"] == 1
    assert info["expense_total"] == 86400


def test_sms_lines_are_parsed_and_cancel_skipped():
    text = p.SAMPLE_SMS
    items, info = p.parse_consumption_text(text, ref=REF)
    assert info["format"] == "lines"
    assert len(items) == 4  # 취소 1줄 제외
    assert info["skipped"] >= 1
    names = [i["name"] for i in items]
    assert "이마트" in names and "카페 온도" in names
    assert items[-1]["date"] == "2026-12-18"
    assert items[-1]["amount"] == 4500
    assert items[0]["time"] == "12:11"


def test_duplicate_sms_lines_are_deduped():
    line = "[Web발신] [데모카드] 12/16 12:11 (일시불) 스타벅스 6,100원"
    items, info = p.parse_consumption_text(line + "\n" + line, ref=REF)
    assert len(items) == 1
    assert info["skipped"] == 1


def test_month_day_date_uses_reference_year():
    items, _ = p.parse_consumption_text(
        "[Web발신] [데모카드] 12/18 09:10 (일시불) 카페 온도 4,500원", ref=REF)
    assert items[0]["date"] == "2026-12-18"


def test_won_and_comma_amounts():
    assert p.parse_amount("128,400원") == 128400
    assert p.parse_amount("₩13,500") == 13500
    assert p.parse_amount("(5,000)") == -5000
    assert p.parse_amount("") is None
    assert p.parse_amount("abc") is None


def test_empty_text_returns_empty_info():
    items, info = p.parse_consumption_text("   \n  ", ref=REF)
    assert items == []
    assert info["format"] == "empty"


def test_csv_template_parses_to_four_rows():
    items, info = p.parse_consumption_text(p.CSV_TEMPLATE, ref=REF)
    assert len(items) == 4
    assert info["format"] == "table"


def test_tab_delimited_table():
    text = "일자\t상호\t금액\n2026-12-01\tGS25\t3,200\n2026-12-02\tCU\t5,100\n"
    items, info = p.parse_consumption_text(text, ref=REF)
    assert info["format"] == "table"
    assert [i["amount"] for i in items] == [3200, 5100]
