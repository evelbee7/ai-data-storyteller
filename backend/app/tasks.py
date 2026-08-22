"""Реєстр фонових задач аналізу.

In-memory стан для полінгу + готові звіти на диску (storage/reports/{id}.json),
щоб після перезапуску сервера звіти залишались доступними.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

STAGES = ("parse", "facts", "charts", "llm", "done")

STAGE_MESSAGES = {
    "parse": "Читаємо й типізуємо файл…",
    "facts": "Рахуємо метрики, кореляції, викиди…",
    "charts": "Будуємо графіки…",
    "llm": "Пишемо історію даних (LLM)…",
    "done": "Готово",
}


@dataclass
class TaskState:
    task_id: str
    filename: str
    status: str = "queued"  # queued | running | done | error
    stage: str | None = None
    message: str | None = None
    error: str | None = None
    started_monotonic: float = field(default_factory=time.monotonic)
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def to_public(self) -> dict:
        return {
            "task_id": self.task_id,
            "filename": self.filename,
            "status": self.status,
            "stage": self.stage,
            "message": self.error or self.message,
            "elapsed_s": round(time.monotonic() - self.started_monotonic, 1),
            "created_at": self.created_at,
        }


_REGISTRY: dict[str, TaskState] = {}
_LOCK = threading.Lock()


def register(task_id: str, filename: str) -> TaskState:
    with _LOCK:
        state = TaskState(task_id=task_id, filename=filename)
        _REGISTRY[task_id] = state
        return state


def update(task_id: str, **fields) -> None:
    with _LOCK:
        state = _REGISTRY.get(task_id)
        if state is None:
            return
        for name, value in fields.items():
            setattr(state, name, value)


def get(task_id: str) -> TaskState | None:
    with _LOCK:
        return _REGISTRY.get(task_id)
