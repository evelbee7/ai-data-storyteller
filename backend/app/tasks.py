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
    finished_elapsed: float | None = None
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def to_public(self) -> dict:
        if self.finished_elapsed is not None:
            elapsed = self.finished_elapsed
        else:
            elapsed = round(time.monotonic() - self.started_monotonic, 1)
        return {
            "task_id": self.task_id,
            "filename": self.filename,
            "status": self.status,
            "stage": self.stage,
            "message": self.error or self.message,
            "elapsed_s": elapsed,
            "created_at": self.created_at,
        }


_REGISTRY: dict[str, TaskState] = {}
_LOCK = threading.Lock()

# Completed tasks older than this are evicted from memory (reports remain on disk)
_TTL_SECONDS = 3600


def _evict_stale() -> None:
    """Remove finished tasks older than _TTL_SECONDS. Must be called under _LOCK."""
    now = time.monotonic()
    stale = [
        tid
        for tid, s in _REGISTRY.items()
        if s.status in ("done", "error")
        and s.finished_elapsed is not None
        and (now - s.started_monotonic - s.finished_elapsed) > _TTL_SECONDS
    ]
    for tid in stale:
        del _REGISTRY[tid]


def register(task_id: str, filename: str) -> TaskState:
    with _LOCK:
        _evict_stale()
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
        if fields.get("status") in ("done", "error"):
            # фіксуємо тривалість: після завершення elapsed не росте
            state.finished_elapsed = round(time.monotonic() - state.started_monotonic, 1)


def get(task_id: str) -> TaskState | None:
    with _LOCK:
        return _REGISTRY.get(task_id)
