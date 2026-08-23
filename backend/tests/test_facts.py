import json
from pathlib import Path

import pytest

from app.core.facts import compute_facts
from app.core.parser import parse_table

FIXTURES = Path(__file__).parent / "fixtures"


def facts_of(name: str) -> dict:
    table = parse_table(name, (FIXTURES / name).read_bytes())
    return compute_facts(table).to_dict()


class TestSchema:
    def test_sales_schema(self):
        f = facts_of("sales_cp1251.csv")
        assert f["schema"]["n_rows"] == 25
        assert f["schema"]["duplicate_rows"] == 1
        assert "Дохід, грн" in f["schema"]["numeric_columns"]
        assert "Регіон" in f["schema"]["categorical_columns"]
        assert f["schema"]["datetime_columns"] == []

    def test_finance_schema(self):
        f = facts_of("finance_utf8bom.csv")
        assert f["schema"]["datetime_columns"] == ["Дата"]
        assert "Нотатки" in f["schema"]["text_columns"]


class TestColumnStats:
    def test_numeric_stats_sales(self):
        f = facts_of("sales_cp1251.csv")
        col = next(c for c in f["columns"] if c["name"] == "Дохід, грн")
        assert col["role"] == "numeric"
        assert col["count"] == 24  # 25 рядків - 1 пропуск
        assert col["max"] == pytest.approx(170500.0)
        assert col["min"] == pytest.approx(39200.0)
        assert col["missing_pct"] == pytest.approx(4.0)

    def test_categorical_top_values(self):
        f = facts_of("sales_cp1251.csv")
        col = next(c for c in f["columns"] if c["name"] == "Регіон")
        top = col["top_values"]
        # Київ: 8 рядків + дублікат = 9 з 25
        assert top[0] == {"value": "Київ", "count": 9, "share_pct": pytest.approx(36.0)}
        assert len(top) == 3  # 3 регіони

    def test_datetime_range_hr(self):
        f = facts_of("hr_dirty.xlsx")
        col = next(c for c in f["columns"] if c["name"] == "Дата найму")
        assert col["role"] == "datetime"
        assert col["min"] == "2024-01-15"
        assert col["max"] == "2024-05-30"


class TestTimeseries:
    def test_finance_monthly_growth(self):
        f = facts_of("finance_utf8bom.csv")
        ts = f["timeseries"]
        assert ts is not None
        assert ts["time_column"] == "Дата"
        metric = next(m for m in ts["metrics"] if m["column"] == "Прибуток")
        # місячні суми: січ -1050, лют 3290, бер 4210, кві 2690, тра 4180, чер 1980
        assert metric["last_period"] == "2024-06"
        assert metric["last_period_total"] == pytest.approx(1980.0)
        assert metric["prev_period_total"] == pytest.approx(4180.0)
        assert metric["growth_last_pct"] == pytest.approx((1980 - 4180) / 4180 * 100, rel=1e-3)
        assert len(metric["monthly"]) == 6

    def test_no_datetime_means_no_timeseries(self):
        assert facts_of("sales_cp1251.csv")["timeseries"] is None


class TestCorrelations:
    def test_threshold_respected(self):
        f = facts_of("sales_cp1251.csv")
        for pair in f["correlations"]:
            assert abs(pair["pearson"]) > 0.7
            assert {"column_a", "column_b", "pearson"} <= set(pair)

    def test_sales_income_leads_correlated(self):
        # дохід і ліди майже лінійні в цьому fixture
        f = facts_of("sales_cp1251.csv")
        pair = next(
            (
                p
                for p in f["correlations"]
                if {p["column_a"], p["column_b"]} == {"Дохід, грн", "Кількість лідів"}
            ),
            None,
        )
        assert pair is not None
        assert pair["pearson"] > 0.9


class TestGroups:
    def test_hr_department_salary(self):
        f = facts_of("hr_dirty.xlsx")
        g = next(
            g
            for g in f["groups"]
            if g["group_column"] == "Відділ" and g["value_column"].startswith("Зарплата")
        )
        # IT: 85000 + 90000 + 88000 = 263000 — найбільша сума
        assert g["top"]["value"] == "IT"
        assert g["top"]["sum"] == pytest.approx(263000.0)

    def test_groups_structure(self):
        f = facts_of("sales_cp1251.csv")
        assert all({"group_column", "value_column", "top", "bottom"} <= set(g) for g in f["groups"])


class TestOutliers:
    def test_finance_negative_outlier(self):
        f = facts_of("finance_utf8bom.csv")
        profit_outliers = [o for o in f["outliers"] if o["column"] == "Прибуток"]
        # -2200 — за межами Q1 - 1.5*IQR (єдиний викид у цій колонці)
        assert len(profit_outliers) == 1
        assert profit_outliers[0]["value"] == pytest.approx(-2200.0)
        assert isinstance(profit_outliers[0]["row"], int)

    def test_outliers_within_bounds(self):
        for name in ("sales_cp1251.csv", "finance_utf8bom.csv"):
            f = facts_of(name)
            table = parse_table(name, (FIXTURES / name).read_bytes())
            for o in f["outliers"]:
                s = table.df[o["column"]].dropna()
                q1, q3 = s.quantile(0.25), s.quantile(0.75)
                iqr = q3 - q1
                # значення беремо з повного df за позицією рядка (dropna зміщує індекси)
                value = table.df.iloc[o["row"]][o["column"]]
                assert (value < q1 - 1.5 * iqr) or (value > q3 + 1.5 * iqr)


class TestTopColumns:
    def test_shape(self):
        for name in ("sales_cp1251.csv", "hr_dirty.xlsx", "finance_utf8bom.csv"):
            top = facts_of(name)["top_columns"]
            assert isinstance(top, list)
            assert 1 <= len(top) <= 5
            assert all(isinstance(c, str) for c in top)

    def test_datetime_and_numeric_priority(self):
        f = facts_of("finance_utf8bom.csv")
        assert "Дата" in f["top_columns"]  # datetime має пріоритет


class TestJsonSerializable:
    def test_all_fixtures_json_dumps(self):
        for name in ("sales_cp1251.csv", "hr_dirty.xlsx", "finance_utf8bom.csv"):
            text = json.dumps(facts_of(name), ensure_ascii=False)
            assert "schema" in text  # серіалізація не впала і дані є
