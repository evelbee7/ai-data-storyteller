"""Детермінований EDA-движок (етап 3 плану, розділ 4.2).

Обчислює УСІ числа звіту: статистики, викиди IQR, темп зростання,
кореляції, топ-групи, рейтинг «головних» колонок. LLM ці факти лише
перефразовує — жодного числа, якого немає у facts, у звіті бути не може.

Усі значення — рідні Python-типи (float/int/str/None), щоб to_dict()
гарантовано серіалізувався в JSON без numpy-конвертацій.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from app.core.parser import (
    ROLE_CATEGORICAL,
    ROLE_DATETIME,
    ROLE_EMPTY,
    ROLE_NUMERIC,
    ROLE_TEXT,
    ParsedTable,
)

_CORRELATION_THRESHOLD = 0.7
_MAX_CORRELATION_PAIRS = 10
_TOP_COLUMNS_LIMIT = 5
_MAX_TIMESERIES_METRICS = 3
_MAX_MONTHLY_POINTS = 24
_MAX_GROUP_FACTS = 20
_MAX_OUTLIERS_PER_COLUMN = 3
_MAX_OUTLIER_COLUMNS = 5


@dataclass
class FactsReport:
    """Компактний JSON-сумісний набір фактів для LLM і дашборда."""

    schema: dict
    columns: list[dict]
    timeseries: dict | None
    correlations: list[dict]
    groups: list[dict]
    outliers: list[dict]
    top_columns: list[str]

    def to_dict(self) -> dict:
        return {
            "schema": self.schema,
            "columns": self.columns,
            "timeseries": self.timeseries,
            "correlations": self.correlations,
            "groups": self.groups,
            "outliers": self.outliers,
            "top_columns": self.top_columns,
        }


def compute_facts(table: ParsedTable) -> FactsReport:
    df = table.df
    roles = {c.name: c.role for c in table.columns}
    numeric = [n for n, r in roles.items() if r == ROLE_NUMERIC]
    categorical = [n for n, r in roles.items() if r == ROLE_CATEGORICAL]
    datetimes = [n for n, r in roles.items() if r == ROLE_DATETIME]

    schema = {
        "n_rows": int(table.n_rows_source),
        "n_columns": int(len(table.columns)),
        "duplicate_rows": int(table.duplicate_rows),
        "numeric_columns": numeric,
        "categorical_columns": categorical,
        "datetime_columns": datetimes,
        "text_columns": [n for n, r in roles.items() if r == ROLE_TEXT],
        "empty_columns": [n for n, r in roles.items() if r == ROLE_EMPTY],
    }

    return FactsReport(
        schema=schema,
        columns=[_column_facts(df, name, role) for name, role in roles.items()],
        timeseries=_timeseries_facts(df, datetimes, numeric),
        correlations=_correlation_facts(df, numeric),
        groups=_group_facts(df, categorical, numeric),
        outliers=_outlier_facts(df, numeric),
        top_columns=_top_columns(df, roles),
    )


# ---------- допоміжне ----------

def _round(value, digits: int = 4):
    """float без NaN; None замість NaN."""
    if value is None:
        return None
    value = float(value)
    return None if math.isnan(value) else round(value, digits)


# ---------- статистики колонок ----------

def _column_facts(df: pd.DataFrame, name: str, role: str) -> dict:
    series = df[name]
    base = {
        "name": name,
        "role": role,
        "missing_pct": _round(float(series.isna().mean()) * 100, 1),
    }

    if role == ROLE_NUMERIC:
        s = series.dropna()
        return base | {
            "count": int(s.size),
            "min": _round(s.min(), 2),
            "max": _round(s.max(), 2),
            "mean": _round(s.mean(), 2),
            "median": _round(s.median(), 2),
            "std": _round(s.std(), 2),
        }

    if role == ROLE_CATEGORICAL:
        total = int(series.notna().sum())
        top = series.value_counts().head(5)
        return base | {
            "top_values": [
                {"value": str(v), "count": int(c), "share_pct": _round(c / total * 100, 1) if total else None}
                for v, c in top.items()
            ]
        }

    if role == ROLE_DATETIME:
        s = series.dropna()
        return base | {
            "min": str(s.min().date()),
            "max": str(s.max().date()),
            "span_days": _round((s.max() - s.min()).total_seconds() / 86400, 1),
        }

    if role == ROLE_TEXT:
        return base | {"unique_count": int(series.nunique(dropna=True))}

    return base  # ROLE_EMPTY


# ---------- часові ряди ----------

def _timeseries_facts(df: pd.DataFrame, datetime_cols: list[str], numeric_cols: list[str]) -> dict | None:
    if not datetime_cols or not numeric_cols:
        return None
    time_col = datetime_cols[0]
    frame = df[[time_col] + numeric_cols].dropna(subset=[time_col]).sort_values(time_col)
    periods = frame[time_col].dt.to_period("M")
    monthly = frame.groupby(periods, observed=True)[numeric_cols].sum().tail(_MAX_MONTHLY_POINTS)
    if len(monthly) < 2:
        return None

    metrics = []
    for col in numeric_cols[:_MAX_TIMESERIES_METRICS]:
        series = monthly[col].dropna()
        if len(series) < 2:
            continue
        first, prev, last = (float(series.iloc[0]), float(series.iloc[-2]), float(series.iloc[-1]))
        metrics.append(
            {
                "column": col,
                "first_period": str(series.index[0]),
                "last_period": str(series.index[-1]),
                "first_period_total": _round(first, 2),
                "prev_period_total": _round(prev, 2),
                "last_period_total": _round(last, 2),
                "growth_last_pct": None if prev == 0 else _round((last - prev) / prev * 100, 2),
                "change_first_to_last_pct": None if first == 0 else _round((last - first) / first * 100, 2),
                "monthly": [
                    {"period": str(p), "value": _round(float(v), 2)} for p, v in series.items()
                ],
            }
        )
    if not metrics:
        return None
    return {"time_column": time_col, "metrics": metrics}


# ---------- кореляції ----------

def _correlation_facts(df: pd.DataFrame, numeric_cols: list[str]) -> list[dict]:
    if len(numeric_cols) < 2:
        return []
    corr = df[numeric_cols].corr()
    pairs = []
    for i, a in enumerate(numeric_cols):
        for b in numeric_cols[i + 1 :]:
            r = corr.loc[a, b]
            if pd.notna(r) and abs(float(r)) > _CORRELATION_THRESHOLD:
                pairs.append({"column_a": a, "column_b": b, "pearson": _round(r, 3)})
    pairs.sort(key=lambda p: abs(p["pearson"]), reverse=True)
    return pairs[:_MAX_CORRELATION_PAIRS]


# ---------- групи ----------

def _group_facts(df: pd.DataFrame, categorical_cols: list[str], numeric_cols: list[str]) -> list[dict]:
    groups = []
    for cat in categorical_cols[:3]:
        uniq = int(df[cat].nunique(dropna=True))
        if uniq < 2 or uniq > 50:
            continue
        for num in numeric_cols[:3]:
            agg = df.groupby(cat, observed=True)[num].sum().dropna()
            if len(agg) < 2:
                continue
            total = float(agg.sum())
            top_sum, bot_sum = float(agg.max()), float(agg.min())
            groups.append(
                {
                    "group_column": cat,
                    "value_column": num,
                    "top": {
                        "value": str(agg.idxmax()),
                        "sum": _round(top_sum, 2),
                        "share_pct": None if total == 0 else _round(top_sum / total * 100, 1),
                    },
                    "bottom": {
                        "value": str(agg.idxmin()),
                        "sum": _round(bot_sum, 2),
                        "share_pct": None if total == 0 else _round(bot_sum / total * 100, 1),
                    },
                }
            )
            if len(groups) >= _MAX_GROUP_FACTS:
                return groups
    return groups


# ---------- викиди ----------

def _outlier_facts(df: pd.DataFrame, numeric_cols: list[str]) -> list[dict]:
    outliers = []
    for col in numeric_cols[:_MAX_OUTLIER_COLUMNS]:
        s = df[col].dropna()
        if s.size < 4:
            continue
        q1, q3 = s.quantile(0.25), s.quantile(0.75)
        iqr = q3 - q1
        lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        outside = s[(s < lower) | (s > upper)]
        if outside.empty:
            continue
        by_deviation = (outside - s.median()).abs().sort_values(ascending=False)
        for idx in by_deviation.index[:_MAX_OUTLIERS_PER_COLUMN]:
            outliers.append({"column": col, "value": _round(s[idx], 2), "row": int(idx)})
    return outliers


# ---------- рейтинг головних колонок ----------

def _top_columns(df: pd.DataFrame, roles: dict[str, str]) -> list[str]:
    scores: dict[str, float] = {}
    for name, role in roles.items():
        s = df[name]
        fill = float(s.notna().mean())
        if role == ROLE_DATETIME:
            scores[name] = 3.0 + fill
        elif role == ROLE_NUMERIC:
            sv = s.dropna()
            if sv.empty:
                continue
            mean = abs(float(sv.mean()))
            std = float(sv.std())
            cv = (std / mean) if mean else (1.0 if std > 0 else 0.0)
            scores[name] = 2.0 + fill + min(cv, 1.0)
        elif role == ROLE_CATEGORICAL:
            uniq = int(s.nunique(dropna=True))
            if 2 <= uniq <= 50:
                scores[name] = 1.0 + fill
    ranked = sorted(scores, key=scores.get, reverse=True)
    return ranked[:_TOP_COLUMNS_LIMIT]
