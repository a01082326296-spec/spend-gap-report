# -*- coding: utf-8 -*-
import io
import json

from app import create_app


def test_index_has_required_notice_and_attribution(client):
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "출처: GenRank.com" in html
    assert "AI 추천 언급 순위이며 품질·판매 순위 아님" in html
    assert "측정 주" in html
    assert "합성 데모 120건" in html


def test_health_reports_sample_mode(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert data["mode"] == "sample"
    assert data["sample"] is True
    assert data["has_api_key"] is False
    assert data["week_start"] == "2026-12-20"
    assert data["fixed_notice"] == "AI 추천 언급 순위이며 품질·판매 순위 아님"
    assert data["attribution"]["label"] == "출처: GenRank.com"
    # 키처럼 보이는 값은 응답에 없다
    assert "grk_" not in json.dumps(data)


def test_demo_returns_120_transactions(client):
    resp = client.get("/api/demo")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert len(data["items"]) == 120
    assert data["meta"]["count"] == 120
    assert data["items"][0]["id"] == "demo-001"


def test_sample_csv_download_and_parse_roundtrip(client):
    csv_resp = client.get("/api/sample-csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["Content-Type"]
    parsed = client.post("/api/parse", json={"text": csv_resp.get_data(as_text=True)})
    assert parsed.status_code == 200
    body = parsed.get_json()
    assert body["ok"] is True
    assert len(body["items"]) == 4
    assert body["info"]["format"] == "table"


def test_parse_json_sms(client):
    text = "[Web발신] [데모카드] 12/18 09:10 (일시불) 카페 온도 4,500원\n" \
           "[Web발신] [데모카드] 12/18 10:00 승인취소 스타벅스 6,100원\n"
    resp = client.post("/api/parse", json={"text": text})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert len(data["items"]) == 1
    assert data["items"][0]["name"] == "카페 온도"


def test_parse_multipart_file(client):
    csv_bytes = "날짜,가맹점,금액\n2026-12-01,GS25,3200\n2026-12-02,CU,5100\n".encode("utf-8")
    resp = client.post("/api/parse", data={"file": (io.BytesIO(csv_bytes), "spend.csv")},
                       content_type="multipart/form-data")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert [i["name"] for i in data["items"]] == ["GS25", "CU"]


def test_parse_rejects_empty(client):
    resp = client.post("/api/parse", json={"text": "  "})
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "EMPTY_TEXT"


def test_report_endpoint_with_demo(client):
    items = client.get("/api/demo").get_json()["items"]
    resp = client.post("/api/report", json={"transactions": items, "source": "demo"})
    assert resp.status_code == 200
    report = resp.get_json()
    assert report["ok"] is True
    assert report["sample"] is True
    assert report["week_start"] == "2026-12-20"
    assert report["attribution"]["label"] == "출처: GenRank.com"
    assert report["fixed_notice"] == "AI 추천 언급 순위이며 품질·판매 순위 아님"
    assert report["source"] == "demo"
    assert len(report["categories"]) == 6
    assert all(c["attribution"]["label"] == "출처: GenRank.com" for c in report["categories"])
    assert all(c["week_start"] == "2026-12-20" for c in report["categories"])
    assert report["summary"]["expense_count"] == 120


def test_report_validation_errors(client):
    resp = client.post("/api/report", json={"transactions": "nope"})
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "INVALID_TRANSACTIONS"
    resp = client.post("/api/report", json={})
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "MISSING_TRANSACTIONS"
    resp = client.post("/api/report", json={"transactions": []})
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "NO_VALID_TRANSACTIONS"
    resp = client.get("/api/report")
    assert resp.status_code == 405
    assert resp.get_json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_snapshot_endpoint(client):
    resp = client.get("/api/snapshot?refresh=1")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert data["week_start"] == "2026-12-20"
    assert len(data["categories"]) == 6
    assert data["sample"] is True
    assert data["attribution"]["label"] == "출처: GenRank.com"


def test_unknown_api_is_json_404(client):
    resp = client.get("/api/nope")
    assert resp.status_code == 404
    assert resp.get_json()["error"]["code"] == "NOT_FOUND"


def test_live_mode_key_not_leaked_in_error(tmp_path):
    app = create_app({
        "GENRANK_API_KEY": "fake-key-value-should-not-leak",
        "GENRANK_API_BASE": "http://127.0.0.1:9/api/v2",  # 연결 실패를 유도
        "GENRANK_TIMEOUT": "0.5",
        "GENRANK_CACHE_DIR": str(tmp_path / "cache"),
    })
    app.config.update(TESTING=True)
    c = app.test_client()
    h = c.get("/api/health").get_json()
    assert h["mode"] == "live"
    assert h["has_api_key"] is True
    assert "fake-key-value-should-not-leak" not in json.dumps(h)
    resp = c.post("/api/report", json={"transactions": [{"name": "스타벅스", "amount": 6000}]})
    assert resp.status_code in (429, 503)
    body = resp.get_json()
    assert body["ok"] is False
    assert "fake-key-value-should-not-leak" not in json.dumps(body)
