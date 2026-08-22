"""Генерація графіків (етап 6 плану, розділ 4.4).

Тип графіка обирає код за типами колонок: datetime+числова → лінія,
категоріальна+числова → bar top-10, числова+числова → scatter,
одна числова → гістограма. Максимум 4–6 графіків, plotly figure JSON.
"""

from __future__ import annotations


def build_charts(df, facts) -> list[dict]:
    raise NotImplementedError("Етап 6 за планом: plotly-графіки.")
