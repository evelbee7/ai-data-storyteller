"""Промпти та пост-перевірка чисел у наративі (етап 4 плану, розділ 4.3).

Пост-перевірка: кожне число у тексті LLM має бути присутнім у facts
(з допуском округлення); інакше — retry або підстановка факту.
"""

from __future__ import annotations


def build_storyteller_prompt(facts: dict) -> str:
    raise NotImplementedError("Етап 4 за планом: промпт для Qwen.")


def verify_numbers(text: str, facts: dict) -> list[str]:
    """Повертає список чисел у text, яких немає у facts."""
    raise NotImplementedError("Етап 4 за планом: пост-перевірка чисел.")
