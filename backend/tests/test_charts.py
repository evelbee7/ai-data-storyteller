"""Тести генерації графіків (етап 6): вибір типу за даними і JSON-сумісність."""

import json
from pathlib import Path

import pytest

from app.core.charts import build_charts
from app.core.facts import compute_facts
from app.core.parser import parse_table

FIXTURES = Path(__file__).parent / "fixtures"


def charts_of(name: str) -> tuple[list[dict], dict, object]:
    table = parse_table(name, (FIXTURES / name).read_bytes())
    facts = compute_facts(table).to_dict()
    return build_charts(table.df, facts), facts, table


class TestChartSelection:
    def test_sales_has_bars_scatter_and_histogram(self):
        charts, _, _ = charts_of("sales_cp1251.csv")
        kinds = [c["kind"] for c in charts]
        assert "bar" in kinds
        assert "scatter" in kinds  # Дохід ↔ Кількість лідів кореляція > 0.9
        assert "histogram" in kinds  # перша числова колонка без власного графіка
        assert "line" not in kinds  # немає datetime-колонки

    def test_finance_has_line_from_timeseries(self):
        charts, facts, _ = charts_of("finance_utf8bom.csv")
        line = next((c for c in charts if c["kind"] == "line"), None)
        assert line is not None
        metric = facts["timeseries"]["metrics"][0]
        assert metric["column"] in line["title"]

    def test_max_six_charts(self):
        for name in ("sales_cp1251.csv", "hr_dirty.xlsx", "finance_utf8bom.csv"):
            charts, _, _ = charts_of(name)
            assert 1 <= len(charts) <= 6
            assert [c["id"] for c in charts] == [f"chart_{i}" for i in range(1, len(charts) + 1)]

    def test_hr_has_bar_for_departments(self):
        charts, _, _ = charts_of("hr_dirty.xlsx")
        bar_titles = [c["title"] for c in charts if c["kind"] == "bar"]
        assert any("Відділ" in t for t in bar_titles)


class TestChartContent:
    def test_bar_values_match_groupby(self):
        charts, _, table = charts_of("sales_cp1251.csv")
        bar = next(c for c in charts if c["kind"] == "bar" and "Регіон" in c["title"])
        # числову колонку беремо з заголовку «X» за «Регіон» — вибір робить рейтинг
        num = bar["title"].split(" за ")[0].strip("«»")
        expected = table.df.groupby("Регіон", observed=True)[num].sum()
        trace = bar["plotly"]["data"][0]
        for label, value in zip(trace["x"], trace["y"]):
            assert value == pytest.approx(expected[label])

    def test_line_points_from_monthly_facts(self):
        charts, facts, _ = charts_of("finance_utf8bom.csv")
        line = next(c for c in charts if c["kind"] == "line")
        trace = line["plotly"]["data"][0]
        metric = facts["timeseries"]["metrics"][0]
        assert trace["x"] == [p["period"] for p in metric["monthly"]]
        assert len(trace["y"]) == 6

    def test_each_chart_has_title_and_axes(self):
        for name in ("sales_cp1251.csv", "hr_dirty.xlsx", "finance_utf8bom.csv"):
            charts, _, _ = charts_of(name)
            for chart in charts:
                assert chart["title"]
                assert chart["plotly"]["data"], f"{name}/{chart['id']} без даних"
                assert chart["plotly"]["layout"]["height"] == 320

    def test_x_y_lengths_equal(self):
        charts, _, _ = charts_of("sales_cp1251.csv")
        for chart in charts:
            for trace in chart["plotly"]["data"]:
                if "x" in trace and "y" in trace:
                    assert len(trace["x"]) == len(trace["y"])


class TestJsonSerializable:
    def test_all_charts_json_dumps(self):
        for name in ("sales_cp1251.csv", "hr_dirty.xlsx", "finance_utf8bom.csv"):
            charts, _, _ = charts_of(name)
            text = json.dumps(charts, ensure_ascii=False)
            assert "chart_1" in text
