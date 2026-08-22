from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

FIXTURES = Path(__file__).parent / "fixtures"
client = TestClient(app)


def test_health():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"]


def test_upload_cp1251_csv():
    data = (FIXTURES / "sales_cp1251.csv").read_bytes()
    resp = client.post(
        "/api/upload",
        files={"file": ("sales_cp1251.csv", data, "text/csv")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["n_rows"] == 25
    assert body["duplicate_rows"] == 1
    assert body["columns"][0]["name"] == "Місяць"
    assert len(body["preview"]) == 25  # < preview_rows ліміту


def test_upload_xlsx():
    data = (FIXTURES / "hr_dirty.xlsx").read_bytes()
    resp = client.post(
        "/api/upload",
        files={"file": ("hr_dirty.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert [c["name"] for c in body["columns"]] == [
        "ПІБ", "Дата найму", "Відділ", "Зарплата, грн",
    ]
    assert next(c for c in body["columns"] if c["name"] == "Дата найму")["role"] == "datetime"
    # дати у preview серіалізуються ISO-форматом
    assert body["preview"][0]["Дата найму"].startswith("2024-01-15")


def test_upload_unsupported_returns_422():
    resp = client.post("/api/upload", files={"file": ("doc.txt", b"hello", "text/plain")})
    assert resp.status_code == 422
    assert "Непідтримуваний" in resp.json()["detail"]


def test_upload_empty_returns_422():
    resp = client.post("/api/upload", files={"file": ("empty.csv", b"", "text/csv")})
    assert resp.status_code == 422


def test_upload_includes_facts():
    data = (FIXTURES / "finance_utf8bom.csv").read_bytes()
    resp = client.post(
        "/api/upload", files={"file": ("finance_utf8bom.csv", data, "text/csv")}
    )
    assert resp.status_code == 200
    facts = resp.json()["facts"]
    assert facts["schema"]["n_rows"] == 12
    assert facts["timeseries"]["time_column"] == "Дата"
    assert facts["top_columns"]


def test_analyze_and_status_are_stage5_stubs():
    assert client.post("/api/analyze").status_code == 501
    assert client.get("/api/status/abc").status_code == 501
