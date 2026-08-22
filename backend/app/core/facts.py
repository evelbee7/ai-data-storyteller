"""Детермінований EDA-движок (етап 3 плану, розділ 4.2).

Обчислює УСІ числа звіту: статистики, викиди IQR, темп зростання,
кореляції, топ-групи, рейтинг «головних» колонок. LLM ці факти лише
перефразовує — жодного числа, якого немає у facts, у звіті бути не може.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from app.core.parser import ParsedTable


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
    raise NotImplementedError("Етап 3 за планом: реалізація facts engine.")
