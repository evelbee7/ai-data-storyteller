"""Клієнт Ollama з JSON-режимом (етап 4 плану, розділ 4.3).

Контракт:
- запит завжди з format="json" і низькою температурою (детермінованість);
- помилки з'єднання (сервер недоступний/таймаут) — LLMConnectionError:
  ретраї безглузді, викликач одразу переходить на fallback;
- помилки відповіді (HTTP-статус, не-JSON у response) — LLMResponseError:
  викликач може ретраїти з фідбеком у промпті.

Валідація Pydantic-схемою і retry-цикл живуть у narrative.py — тут тільки транспорт.
"""

from __future__ import annotations

import json

import httpx

from app.config import Settings


class LLMError(Exception):
    """Базова помилка взаємодії з LLM."""


class LLMConnectionError(LLMError):
    """Ollama недоступний або не відповів у час — ретрай не допоможе."""


class LLMResponseError(LLMError):
    """Ollama відповів, але відповідь непридатна (статус/не-JSON) — можна ретраїти."""


class LLMClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_s: int = 120,
        temperature: float = 0.3,
        num_predict: int | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.num_predict = num_predict
        self._http = httpx.Client(timeout=timeout_s, transport=transport)

    def generate_raw(self, system: str, prompt: str) -> dict:
        """Один запит до Ollama; повертає розпарсений JSON-словник відповіді моделі."""
        options: dict = {"temperature": self.temperature}
        if self.num_predict:
            options["num_predict"] = self.num_predict
        payload = {
            "model": self.model,
            "system": system,
            "prompt": prompt,
            "format": "json",
            "stream": False,
            "options": options,
        }
        try:
            resp = self._http.post(f"{self.base_url}/api/generate", json=payload)
            resp.raise_for_status()
            body = resp.json()
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise LLMConnectionError(
                f"Ollama недоступний ({self.base_url}): {type(exc).__name__}"
            ) from exc
        except httpx.HTTPStatusError as exc:
            detail = ""
            try:
                detail = str(exc.response.json().get("error", ""))[:200]
            except Exception:
                pass
            raise LLMResponseError(
                f"Ollama повернув {exc.response.status_code}: {detail or exc.response.text[:200]}"
            ) from exc

        if "error" in body:
            raise LLMResponseError(f"Ollama повідомив про помилку: {str(body['error'])[:300]}")

        text = body.get("response")
        if not isinstance(text, str) or not text.strip():
            raise LLMResponseError("Ollama повернув порожню відповідь.")

        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMResponseError(
                f"Відповідь не є валідним JSON: {text[:120]!r}..."
            ) from exc

        if not isinstance(parsed, dict):
            raise LLMResponseError("Відповідь JSON, але не об'єкт (очікувався словник).")
        return parsed

    def close(self) -> None:
        self._http.close()


def build_client_from_settings(settings: Settings, num_predict: int | None = None) -> LLMClient:
    return LLMClient(
        base_url=settings.ollama_url,
        model=settings.ollama_model,
        timeout_s=settings.llm_timeout_s,
        temperature=settings.llm_temperature,
        num_predict=num_predict,
    )
