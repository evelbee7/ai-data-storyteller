"""Генерація графіків (етап 6 плану, розділ 4.4).

Тип графіка обирає код за типами колонок і фактами:
- datetime + числова → лінія (з facts.timeseries, місячна агрегація);
- категоріальна × числова → bar top-10 за сумою;
- пара сильно корельованих числових → scatter;
- головна числова колонка без графіка → гістограма.

Максимум 6 графіків; кожен — plotly figure JSON для react-plotly.js.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from app.core.parser import ParsedTable

_MAX_CHARTS = 6
_MAX_SCATTER_POINTS = 2000
_LAYOUT = dict(
    template="plotly_white",
    height=320,
    margin=dict(l=52, r=16, t=56, b=44),
    showlegend=False,
)


def build_charts(df: pd.DataFrame, facts: dict) -> list[dict]:
    schema = facts.get("schema", {})
    numeric = schema.get("numeric_columns", [])
    categorical = schema.get("categorical_columns", [])
    top_columns = facts.get("top_columns", [])

    figures: list[tuple[str, str, go.Figure]] = []
    covered: set[str] = set()  # колонки, у яких вже є власний графік

    # 1) лінії динаміки з готових місячних агрегатів facts
    timeseries = facts.get("timeseries")
    if timeseries:
        for metric in timeseries.get("metrics", [])[:2]:
            figures.append(_line_chart(metric))
            covered.add(metric["column"])

    # 2) bar: топ категорій за сумою головної числової метрики
    main_numeric = next((c for c in top_columns if c in numeric), numeric[0] if numeric else None)
    if main_numeric:
        for cat in categorical[:2]:
            figures.append(_bar_chart(df, cat, main_numeric))
        covered.add(main_numeric)

    # 3) scatter для найсильнішої кореляції
    correlations = facts.get("correlations", [])
    if correlations:
        pair = correlations[0]
        figures.append(_scatter_chart(df, pair["column_a"], pair["column_b"]))
        covered.update((pair["column_a"], pair["column_b"]))

    # 4) гістограма першої важливої числової колонки, що ще без власного графіка
    for col in [c for c in top_columns if c in numeric] + numeric:
        if col not in covered:
            figures.append(_histogram(df, col))
            break

    return [
        {"id": f"chart_{i}", "kind": kind, "title": title, "plotly": fig.to_plotly_json()}
        for i, (kind, title, fig) in enumerate(figures[:_MAX_CHARTS], start=1)
    ]


# ---------- побудова фігур ----------


def _line_chart(metric: dict) -> tuple[str, str, go.Figure]:
    periods = [point["period"] for point in metric["monthly"]]
    values = [point["value"] for point in metric["monthly"]]
    fig = go.Figure(go.Scatter(x=periods, y=values, mode="lines+markers"))
    fig.update_layout(title=f"Динаміка: {metric['column']} (за місяцями)", **_LAYOUT)
    fig.update_yaxes(title_text=metric["column"])
    return "line", f"Динаміка «{metric['column']}» за місяцями", fig


def _bar_chart(df: pd.DataFrame, cat: str, num: str) -> tuple[str, str, go.Figure]:
    agg = df.groupby(cat, observed=True)[num].sum().sort_values(ascending=False).head(10)
    fig = go.Figure(go.Bar(x=list(agg.index), y=agg.values.tolist()))
    fig.update_layout(title=f"{num} за {cat} (топ-10)", **_LAYOUT)
    fig.update_yaxes(title_text=f"сума {num}")
    return "bar", f"«{num}» за «{cat}»", fig


def _scatter_chart(df: pd.DataFrame, a: str, b: str) -> tuple[str, str, go.Figure]:
    frame = df[[a, b]].dropna().head(_MAX_SCATTER_POINTS)
    fig = go.Figure(go.Scattergl(x=frame[a], y=frame[b], mode="markers"))
    fig.update_layout(title=f"{a} vs {b} (кореляція)", **_LAYOUT)
    fig.update_xaxes(title_text=a)
    fig.update_yaxes(title_text=b)
    return "scatter", f"Взаємозв'язок «{a}» і «{b}»", fig


def _histogram(df: pd.DataFrame, num: str) -> tuple[str, str, go.Figure]:
    series = df[num].dropna()
    fig = go.Figure(go.Histogram(x=series, nbinsx=20))
    fig.update_layout(title=f"Розподіл: {num}", **_LAYOUT)
    fig.update_xaxes(title_text=num)
    return "histogram", f"Розподіл «{num}»", fig
