import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.routes import get_llm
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
    """Етап 5 реалізовано — окремий клас нижче; тут лишаємо only legacy-перевірку health."""


# ---------- етап 5: analyze / status / report ----------

VALID_PAYLOAD = {
    "executive_summary": "Таблиця охоплює 25 рядків по 3 регіонах з доходом і лідами.",
    "sections": [
        {"title": "Регіони", "text": "Київ дав 1307501.5 грн — 60.6% від загального доходу."},
        {"title": "Якість даних", "text": "Виявлено 1 дублікат рядка і 4.0% пропусків у доході."},
    ],
    "recommendations": ["Перевірити джерело пропущених значень доходу."],
    "chart_captions": {},
}


class FakeLLM:
    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def generate_raw(self, system, prompt):
        self.calls += 1
        return self.payload


class TestAnalyzeFlow:
    def setup_method(self):
        app.dependency_overrides[get_llm] = lambda: FakeLLM(dict(VALID_PAYLOAD))

    def teardown_method(self):
        app.dependency_overrides.pop(get_llm, None)

    def test_analyze_accepts_and_completes(self):
        data = (FIXTURES / "sales_cp1251.csv").read_bytes()
        accepted = client.post(
            "/api/analyze", files={"file": ("sales_cp1251.csv", data, "text/csv")}
        )
        assert accepted.status_code == 202
        task_id = accepted.json()["task_id"]
        assert accepted.json()["status_url"] == f"/api/status/{task_id}"

        # TestClient виконує background-задачу до повернення відповіді
        status = client.get(f"/api/status/{task_id}").json()
        assert status["status"] == "done"
        assert status["stage"] == "done"
        assert status["elapsed_s"] is not None

    def test_report_full_payload(self):
        data = (FIXTURES / "sales_cp1251.csv").read_bytes()
        task_id = client.post(
            "/api/analyze", files={"file": ("sales_cp1251.csv", data, "text/csv")}
        ).json()["task_id"]

        report = client.get(f"/api/report/{task_id}")
        assert report.status_code == 200
        body = report.json()
        assert body["task_id"] == task_id
        assert body["filename"] == "sales_cp1251.csv"
        assert body["facts"]["schema"]["n_rows"] == 25
        assert body["narrative"]["executive_summary"].startswith("Таблиця охоплює 25")
        assert body["llm_meta"]["provider"] == "llm"
        assert len(body["charts"]) >= 3
        assert body["preview"]["n_rows"] == 25
        assert body["preview"]["columns"][0]["name"] == "Місяць"
        assert len(body["preview"]["rows"]) == 25

    def test_report_persisted_on_disk(self):
        data = (FIXTURES / "finance_utf8bom.csv").read_bytes()
        task_id = client.post(
            "/api/analyze", files={"file": ("finance_utf8bom.csv", data, "text/csv")}
        ).json()["task_id"]
        path = Path(__file__).parent / ".." / "storage" / "reports" / f"{task_id}.json"
        assert path.exists()
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["facts"]["timeseries"]["time_column"] == "Дата"

    def test_analyze_error_on_bad_file(self):
        resp = client.post("/api/analyze", files={"file": ("doc.txt", b"hello", "text/plain")})
        assert resp.status_code == 422

    def test_analyze_empty_file_rejected_immediately(self):
        resp = client.post("/api/analyze", files={"file": ("empty.csv", b"", "text/csv")})
        assert resp.status_code == 422

    def test_elapsed_freezes_after_done(self):
        import time as _time

        data = (FIXTURES / "sales_cp1251.csv").read_bytes()
        task_id = client.post(
            "/api/analyze", files={"file": ("sales_cp1251.csv", data, "text/csv")}
        ).json()["task_id"]

        first = client.get(f"/api/status/{task_id}").json()
        _time.sleep(0.05)
        second = client.get(f"/api/status/{task_id}").json()
        assert first["status"] == "done"
        assert first["elapsed_s"] == second["elapsed_s"]  # після done не росте

    def test_unknown_task_status_404(self):
        assert client.get("/api/status/deadbeef").status_code == 404

    def test_unknown_report_404(self):
        assert client.get("/api/report/deadbeef").status_code == 404

    def test_fallback_when_llm_unavailable(self):
        class DeadLLM:
            def generate_raw(self, system, prompt):
                from app.core.llm import LLMConnectionError

                raise LLMConnectionError("Ollama недоступний")

        app.dependency_overrides[get_llm] = lambda: DeadLLM()
        data = (FIXTURES / "sales_cp1251.csv").read_bytes()
        task_id = client.post(
            "/api/analyze", files={"file": ("sales_cp1251.csv", data, "text/csv")}
        ).json()["task_id"]

        body = client.get(f"/api/report/{task_id}").json()
        assert body["llm_meta"]["provider"] == "fallback"
        assert "25 рядків" in body["narrative"]["executive_summary"]
