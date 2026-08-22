"""Клієнт Ollama з JSON-режимом і retry (етап 4 плану, розділ 4.3).

Контракт: запит завжди з format="json" і низькою температурою;
відповідь валідується Pydantic-схемою; до llm_max_retries спроб,
остання — шаблонний fallback-наратив без LLM.
"""

from __future__ import annotations


class LLMClient:
    def __init__(self, base_url: str, model: str, timeout_s: int = 120):
        self.base_url = base_url
        self.model = model
        self.timeout_s = timeout_s

    def generate_json(self, system: str, prompt: str, schema_hint: str) -> dict:
        raise NotImplementedError("Етап 4 за планом: інтеграція з Ollama.")
