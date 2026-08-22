"""Конвеєр аналізу (етап 5): parse -> facts -> charts -> LLM -> звіт на диск.

LLM-провал не валить задачу — generate_narrative повертає fallback-наратив.
Валиться лише парсинг або несподівана внутрішня помилка.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from app.core.charts import build_charts
from app.core.facts import compute_facts
from app.core.llm import LLMClient
from app.core.narrative import generate_narrative
from app.core.parser import ParseLimits, ParsingError, json_records, parse_table
from app import tasks
from app.tasks import STAGE_MESSAGES


def run_analysis(
    task_id: str,
    filename: str,
    data: bytes,
    limits: ParseLimits,
    llm_client: LLMClient,
    storage_dir: Path,
    max_retries: int = 3,
    preview_rows: int = 100,
) -> None:
    started = time.monotonic()
    try:
        tasks.update(task_id, status="running", stage="parse", message=STAGE_MESSAGES["parse"])
        table = parse_table(filename, data, limits=limits)

        tasks.update(task_id, stage="facts", message=STAGE_MESSAGES["facts"])
        facts = compute_facts(table).to_dict()

        tasks.update(task_id, stage="charts", message=STAGE_MESSAGES["charts"])
        charts = build_charts(table.df, facts)

        tasks.update(task_id, stage="llm", message=STAGE_MESSAGES["llm"])
        report, llm_meta = generate_narrative(facts, llm_client, max_retries=max_retries)

        payload = {
            "task_id": task_id,
            "filename": filename,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "elapsed_s": round(time.monotonic() - started, 1),
            "facts": facts,
            "narrative": report.model_dump(),
            "llm_meta": llm_meta,
            "charts": charts,
            "preview": {
                "columns": [vars(c) for c in table.columns],
                "rows": table.preview(preview_rows),
                "n_rows": table.n_rows_source,
                "duplicate_rows": table.duplicate_rows,
                "warnings": table.warnings,
                "encoding": table.encoding,
            },
        }

        reports_dir = storage_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / f"{task_id}.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
        tasks.update(task_id, status="done", stage="done", message=STAGE_MESSAGES["done"])
    except ParsingError as exc:
        tasks.update(
            task_id, status="error", stage=None, error=f"Файл не вдалося прочитати: {exc}"
        )
    except Exception as exc:  # несподіване — задачу позначаємо, сервер живий
        tasks.update(
            task_id, status="error", stage=None, error=f"Внутрішня помилка: {type(exc).__name__}: {exc}"
        )
    finally:
        close = getattr(llm_client, "close", None)
        if callable(close):
            close()
