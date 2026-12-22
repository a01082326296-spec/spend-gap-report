# -*- coding: utf-8 -*-
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

TEXT_EXTS = {".py", ".html", ".js", ".css", ".md", ".json", ".txt", ".example", ".gitignore"}
SKIP_DIRS = {"__pycache__", ".pytest_cache", "cache", ".venv", "venv"}


def iter_text_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix in TEXT_EXTS or path.name in (".env.example", ".gitignore"):
            yield path


def test_no_real_looking_api_keys_in_repo():
    key_re = re.compile(r"grk_[A-Za-z0-9_-]{16,}")
    for path in iter_text_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert not key_re.search(text), "key-like string in %s" % path


def test_no_personal_contact_patterns_in_repo():
    phone_re = re.compile(r"01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}")
    email_re = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    rrn_re = re.compile(r"\b\d{6}\s?-\s?[1-4]\d{6}\b")
    for path in iter_text_files():
        if path.name.startswith("test_"):
            continue  # 테스트 정규식 자체는 제외
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert not phone_re.search(text), "phone-like value in %s" % path
        assert not email_re.search(text), "email-like value in %s" % path
        assert not rrn_re.search(text), "rrn-like value in %s" % path


def test_demo_data_is_120_synthetic_expenses():
    data = json.loads((ROOT / "data" / "demo_transactions.json").read_text(encoding="utf-8"))
    items = data["items"]
    assert len(items) == 120
    assert data["meta"]["count"] == 120
    assert all(i["type"] == "expense" for i in items)
    assert all(i["amount"] > 0 for i in items)
    assert all(i["id"].startswith("demo-") for i in items)
    assert all(re.match(r"^\d{4}-\d{2}-\d{2}$", i["date"]) for i in items)


def test_required_strings_exist_in_frontend_and_server():
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    py = (ROOT / "report_builder.py").read_text(encoding="utf-8")
    for text in (html, js, py):
        assert "출처: GenRank.com" in text
        assert "AI 추천 언급 순위이며 품질·판매 순위 아님" in text
    assert "https://www.genrank.com" in html


def test_surface_leader_chips_are_neutral_when_top1_is_missing():
    # 비아 #2451: Top-1이 없으면(top1Names=[]) 서비스 리더 브랜드 칩을 차이(diff)가 아닌
    # 중립(neutral)으로 표시해야 한다. 비교 기준이 없는데 주황색 차이로 오해하지 않도록.
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    assert "const hasTop1 = top1Names.length > 0;" in js
    assert "else if (!hasTop1) cls += ' neutral';" in js
    assert "else if (top1Names.indexOf(s.brand) < 0) cls += ' diff';" in js
    assert ".chip.neutral" in css
