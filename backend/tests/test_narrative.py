"""Тести narrative: промпт, валідація схеми, пост-перевірка чисел, retry, fallback.

LLM замокано (FakeLLM / підставні payload-и) — Ollama для тестів не потрібен.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.facts import compute_facts
from app.core.llm import LLMConnectionError, LLMResponseError
from app.core.narrative import (
    SYSTEM_PROMPT,
    NarrativeReport,
    build_storyteller_prompt,
    collect_fact_numbers,
    fallback_narrative,
    generate_narrative,
    verify_numbers,
    verify_report_numbers,
)
from app.core.parser import parse_table

FIXTURES = Path(__file__).parent / "fixtures"

# Ручний мінімальний набір фактів із контрольованими числами
MINI_FACTS = {
    "schema": {
        "n_rows": 250,
        "n_columns": 4,
        "duplicate_rows": 0,
        "numeric_columns": ["Revenue"],
        "categorical_columns": ["Region"],
        "datetime_columns": [],
        "text_columns": [],
        "empty_columns": [],
    },
    "columns": [
        {
            "name": "Revenue",
            "role": "numeric",
            "missing_pct": 4.0,
            "count": 240,
            "min": 1000.0,
            "max": 170500.0,
            "mean": 52345.67,
            "median": 44000.0,
            "std": 1200.5,
        }
    ],
    "timeseries": {
        "time_column": "Дата",
        "metrics": [
            {
                "column": "Прибуток",
                "first_period": "2024-01",
                "last_period": "2024-06",
                "first_period_total": -1050.0,
                "prev_period_total": 4180.0,
                "last_period_total": 1980.0,
                "growth_last_pct": -52.63,
                "change_first_to_last_pct": None,
                "monthly": [
                    {"period": "2024-01", "value": -1050.0},
                    {"period": "2024-02", "value": 3290.0},
                    {"period": "2024-03", "value": 4210.0},
                    {"period": "2024-04", "value": 2690.0},
                    {"period": "2024-05", "value": 4180.0},
                    {"period": "2024-06", "value": 1980.0},
                ],
            }
        ],
    },
    "correlations": [],
    "groups": [
        {
            "group_column": "Region",
            "value_column": "Revenue",
            "top": {"value": "Kyiv", "sum": 250000.0, "share_pct": 36.0},
            "bottom": {"value": "Odesa", "sum": 150000.0, "share_pct": 21.7},
        }
    ],
    "outliers": [{"column": "Revenue", "value": -2200.0, "row": 4}],
    "top_columns": ["Revenue", "Region"],
}


def valid_payload(summary="Таблиця охоплює 250 рядків і 4 колонки з динамікою прибутку."):
    return {
        "executive_summary": summary,
        "sections": [
            {
                "title": "Динаміка",
                "text": "У 2024 спад на 52,6%: останній період дав 1980 проти 4180 раніше.",
            },
            {"title": "Групи", "text": "Лідер — Kyiv із сумою 250000.0, це 36% від загального."},
        ],
        "recommendations": ["Перевірити значення -2200 у колонці Revenue."],
        "chart_captions": {},
    }


class FakeLLM:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def generate_raw(self, system, prompt):
        self.calls.append({"system": system, "prompt": prompt})
        if not self.script:
            raise AssertionError("FakeLLM: сценарій вичерпано")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


# ---------- пост-перевірка чисел ----------


class TestVerifyNumbers:
    def test_exact_numbers_pass(self):
        text = "Максимум 170500 при середньому 52345.67, пропуски 4.0%."
        assert verify_numbers(text, MINI_FACTS) == []

    def test_rounding_one_digit(self):
        assert verify_numbers("спад на 52,6%", MINI_FACTS) == []

    def test_rounding_to_int_truncation(self):
        assert verify_numbers("спад на 52%", MINI_FACTS) == []

    def test_rounding_to_nearest(self):
        assert verify_numbers("спад на 53%", MINI_FACTS) == []

    def test_overprecise_invented_number_flagged(self):
        assert verify_numbers("частка 36,4%", MINI_FACTS) == ["36,4"]

    def test_unknown_number_flagged(self):
        assert verify_numbers("дохід 999999 грн", MINI_FACTS) == ["999999"]

    def test_negative_number_passes(self):
        assert verify_numbers("аномалія -2200 у Revenue", MINI_FACTS) == []

    def test_abs_of_negative_passes(self):
        # документований компроміс: напрям передається словами ("спад на 2200")
        assert verify_numbers("спад на 2200", MINI_FACTS) == []

    def test_spaced_thousands(self):
        assert verify_numbers("максимум 170 500 грн", MINI_FACTS) == []

    def test_year_from_date_strings(self):
        assert verify_numbers("у 2024 році", MINI_FACTS) == []

    def test_empty_text(self):
        assert verify_numbers("", MINI_FACTS) == []

    def test_multiple_unknown_all_reported(self):
        unknown = verify_numbers("було 111 і стало 222 при 36%", MINI_FACTS)
        assert unknown == ["111", "222"]

    def test_collect_fact_numbers_content(self):
        allowed = collect_fact_numbers(MINI_FACTS)
        assert 170500.0 in allowed
        assert -52.63 in allowed
        assert 2024.0 in allowed  # з рядків періодів "2024-01"
        assert 999999.0 not in allowed


class TestVerifyReportNumbers:
    def test_clean_report_no_violations(self):
        report = NarrativeReport.model_validate(valid_payload())
        assert verify_report_numbers(report, MINI_FACTS) == {}

    def test_violations_mapped_to_fields(self):
        payload = valid_payload()
        payload["sections"][0]["text"] = "зростання на 777%"
        payload["recommendations"] = ["Додати бюджет 888 у Qi."]
        report = NarrativeReport.model_validate(payload)
        violations = verify_report_numbers(report, MINI_FACTS)
        assert set(violations) == {"sections[0].text", "recommendations[0]"}
        assert violations["sections[0].text"] == ["777"]


# ---------- схема відповіді ----------


class TestNarrativeReportSchema:
    def test_valid_payload_passes_and_strips(self):
        payload = valid_payload(summary="  Таблиця охоплює 250 рядків і 4 колонки з динамікою.  ")
        report = NarrativeReport.model_validate(payload)
        assert report.executive_summary == "Таблиця охоплює 250 рядків і 4 колонки з динамікою."

    def test_missing_recommendations_rejected(self):
        payload = valid_payload()
        del payload["recommendations"]
        with pytest.raises(ValidationError):
            NarrativeReport.model_validate(payload)

    def test_short_summary_rejected(self):
        payload = valid_payload(summary="Коротко.")
        with pytest.raises(ValidationError, match="executive_summary"):
            NarrativeReport.model_validate(payload)

    def test_short_section_text_rejected(self):
        payload = valid_payload()
        payload["sections"][0]["text"] = "ок"
        with pytest.raises(ValidationError):
            NarrativeReport.model_validate(payload)

    def test_empty_recommendation_rejected(self):
        payload = valid_payload()
        payload["recommendations"] = ["", "перевірити дані на 250 рядків"]
        with pytest.raises(ValidationError, match="порожні"):
            NarrativeReport.model_validate(payload)


# ---------- промпт ----------


class TestPrompt:
    def test_contains_facts_and_rules(self):
        prompt = build_storyteller_prompt(MINI_FACTS)
        assert "n_rows" in prompt
        assert "170500.0" in prompt
        assert "Використовуй ЛИШЕ числа" in prompt
        assert "executive_summary" in prompt  # опис схеми

    def test_feedback_absent_by_default(self):
        assert "НЕ ПРОЙШЛА ПЕРЕВІРКУ" not in build_storyteller_prompt(MINI_FACTS)

    def test_feedback_included(self):
        prompt = build_storyteller_prompt(
            MINI_FACTS, feedback="ці числа не містяться у фактах: ['999999']"
        )
        assert "НЕ ПРОЙШЛА ПЕРЕВІРКУ" in prompt
        assert "999999" in prompt


# ---------- retry-оркестрація ----------


class TestGenerateNarrative:
    def test_first_try_success(self):
        llm = FakeLLM([valid_payload()])
        report, meta = generate_narrative(MINI_FACTS, llm, max_retries=3)
        assert meta["provider"] == "llm"
        assert meta["attempts"] == []
        assert report.executive_summary.startswith("Таблиця охоплює 250")
        assert len(llm.calls) == 1
        assert llm.calls[0]["system"] == SYSTEM_PROMPT
        assert "n_rows" in llm.calls[0]["prompt"]

    def test_invalid_json_then_success(self):
        llm = FakeLLM([LLMResponseError("Відповідь не є валідним JSON"), valid_payload()])
        report, meta = generate_narrative(MINI_FACTS, llm, max_retries=3)
        assert meta["provider"] == "llm"
        assert len(meta["attempts"]) == 1
        assert meta["attempts"][0]["stage"] == "llm_response"
        # фідбек потрапив у другий промпт
        assert len(llm.calls) == 2
        assert "НЕ ПРОЙШЛА ПЕРЕВІРКУ" in llm.calls[1]["prompt"]

    def test_schema_violation_then_success(self):
        broken = valid_payload()
        del broken["recommendations"]
        llm = FakeLLM([broken, valid_payload()])
        report, meta = generate_narrative(MINI_FACTS, llm, max_retries=3)
        assert meta["provider"] == "llm"
        assert meta["attempts"][0]["stage"] == "schema"
        assert "валідацію схеми" in llm.calls[1]["prompt"]

    def test_number_violation_then_fixed(self):
        lying = valid_payload(summary="Таблиця охоплює 250 рядків, зростання склало 777%.")
        llm = FakeLLM([lying, valid_payload()])
        report, meta = generate_narrative(MINI_FACTS, llm, max_retries=3)
        assert meta["provider"] == "llm"
        assert meta["attempts"][0]["stage"] == "numbers"
        # фідбек містить саме порушене число
        assert "777" in llm.calls[1]["prompt"]

    def test_all_attempts_fail_falls_back(self):
        llm = FakeLLM([LLMResponseError("1"), LLMResponseError("2"), LLMResponseError("3")])
        report, meta = generate_narrative(MINI_FACTS, llm, max_retries=3)
        assert meta["provider"] == "fallback"
        assert len(meta["attempts"]) == 3
        assert all(a["stage"] == "llm_response" for a in meta["attempts"])
        # fallback — валідний звіт з числами з фактів
        assert "250 рядків" in report.executive_summary

    def test_connection_error_immediate_fallback_no_retry(self):
        llm = FakeLLM([LLMConnectionError("Ollama недоступний")])
        report, meta = generate_narrative(MINI_FACTS, llm, max_retries=3)
        assert meta["provider"] == "fallback"
        assert len(meta["attempts"]) == 1
        assert meta["attempts"][0]["stage"] == "connection"
        assert len(llm.calls) == 1  # ретраїв не було

    def test_fallback_report_passes_schema(self):
        llm = FakeLLM([LLMConnectionError("down")])
        report, meta = generate_narrative(MINI_FACTS, llm)
        assert isinstance(report, NarrativeReport)
        assert report.chart_captions == {}


# ---------- fallback ----------


class TestFallbackNarrative:
    def test_content_from_mini_facts(self):
        report = fallback_narrative(MINI_FACTS)
        assert "250 рядків і 4 колонки" in report.executive_summary
        titles = [s.title for s in report.sections]
        assert "Огляд даних" in titles
        assert "Динаміка" in titles
        assert "Аномалії" in titles

        dynamics = next(s for s in report.sections if s.title == "Динаміка")
        assert "спад" in dynamics.text
        assert "52.63" in dynamics.text
        assert "1980" in dynamics.text
        assert "4180" in dynamics.text

        assert any("-2200" in r for r in report.recommendations)

    def test_no_timeseries_no_dynamics_section(self):
        facts = dict(MINI_FACTS)
        facts["timeseries"] = None
        facts["outliers"] = []
        report = fallback_narrative(facts)
        titles = [s.title for s in report.sections]
        assert "Динаміка" not in titles
        assert "Аномалії" not in titles

    def test_duplicate_recommendation(self):
        facts = dict(MINI_FACTS)
        facts["schema"] = {**MINI_FACTS["schema"], "duplicate_rows": 7}
        report = fallback_narrative(facts)
        assert any("7 дублікатів" in r for r in report.recommendations)

    def test_ukrainian_plural_forms(self):
        from app.core.narrative import _plural

        assert _plural(1, "дублікат", "дублікати", "дублікатів") == "дублікат"
        assert _plural(2, "дублікат", "дублікати", "дублікатів") == "дублікати"
        assert _plural(5, "дублікат", "дублікати", "дублікатів") == "дублікатів"
        assert _plural(11, "дублікат", "дублікати", "дублікатів") == "дублікатів"
        assert _plural(21, "дублікат", "дублікати", "дублікатів") == "дублікат"
        assert _plural(22, "дублікат", "дублікати", "дублікатів") == "дублікати"

    def test_single_duplicate_grammar(self):
        facts = dict(MINI_FACTS)
        facts["schema"] = {**MINI_FACTS["schema"], "duplicate_rows": 1}
        report = fallback_narrative(facts)
        assert any("1 дублікат рядків" in r for r in report.recommendations)


# ---------- інтеграція з реальними facts ----------


class TestRealFactsIntegration:
    def test_sales_facts_narrative_passes_verification(self):
        table = parse_table("sales_cp1251.csv", (FIXTURES / "sales_cp1251.csv").read_bytes())
        facts = compute_facts(table).to_dict()

        top = next(
            g["top"]
            for g in facts["groups"]
            if g["group_column"] == "Регіон" and g["value_column"] == "Дохід, грн"
        )
        assert top["value"] == "Київ"

        payload = {
            "executive_summary": (
                f"Таблиця містить {facts['schema']['n_rows']} рядків по 3 регіонах, "
                "лідерство стабільно тримає Київ."
            ),
            "sections": [
                {
                    "title": "Регіони",
                    "text": f"Київ дав {top['sum']} грн — {top['share_pct']}% від загального доходу.",
                },
                {
                    "title": "Якість даних",
                    "text": f"У колонці доходу {facts['columns'][2]['missing_pct']}% пропусків, "
                    "виявлено 1 дублікат рядка.",
                },
            ],
            "recommendations": ["Перевірити джерело пропущених значень доходу."],
            "chart_captions": {},
        }

        llm = FakeLLM([payload])
        report, meta = generate_narrative(facts, llm, max_retries=3)
        assert meta["provider"] == "llm"
        assert meta["attempts"] == []
        assert "Київ" in report.sections[0].text
