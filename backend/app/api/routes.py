from __future__ import annotations

import json
import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile

from app import __version__
from app import tasks
from app.api.schemas import (
    AnalyzeAccepted,
    HealthResponse,
    TaskStatusResponse,
    UploadResponse,
)
from app.config import Settings, get_settings
from app.core.llm import LLMClient, build_client_from_settings
from app.core.parser import (
    SUPPORTED_EXTENSIONS,
    ParseLimits,
    ParsingError,
    extension_of,
    parse_table,
)
from app.core.facts import compute_facts
from app.services.storyteller import run_analysis

router = APIRouter(prefix="/api", tags=["api"])


def get_llm(settings: Settings = Depends(get_settings)) -> LLMClient:
    return build_client_from_settings(settings, num_predict=settings.llm_num_predict)


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", version=__version__)


@router.post("/upload", response_model=UploadResponse)
async def upload(
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
) -> UploadResponse:
    data = await file.read()
    _check_upload(file.filename or "upload", data, settings)

    try:
        table = parse_table(
            file.filename or "upload",
            data,
            limits=ParseLimits(max_rows=settings.max_rows, max_columns=settings.max_columns),
        )
    except ParsingError as exc:
        raise HTTPException(422, str(exc)) from exc

    facts = compute_facts(table).to_dict()
    return UploadResponse.from_table(table, preview_rows=settings.preview_rows, facts=facts)


@router.post("/analyze", response_model=AnalyzeAccepted, status_code=202)
async def analyze(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
    llm_client: LLMClient = Depends(get_llm),
) -> AnalyzeAccepted:
    data = await file.read()
    filename = file.filename or "upload"
    _check_upload(filename, data, settings)

    task_id = secrets.token_hex(6)
    tasks.register(task_id, filename)

    uploads_dir = settings.storage_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    (uploads_dir / f"{task_id}{extension_of(filename)}").write_bytes(data)

    background_tasks.add_task(
        run_analysis,
        task_id=task_id,
        filename=filename,
        data=data,
        limits=ParseLimits(max_rows=settings.max_rows, max_columns=settings.max_columns),
        llm_client=llm_client,
        storage_dir=settings.storage_dir,
        max_retries=settings.llm_max_retries,
        preview_rows=settings.preview_rows,
    )
    return AnalyzeAccepted(task_id=task_id, status_url=f"/api/status/{task_id}")


@router.get("/status/{task_id}", response_model=TaskStatusResponse)
def status(task_id: str, settings: Settings = Depends(get_settings)) -> TaskStatusResponse:
    state = tasks.get(task_id)
    if state is not None:
        return TaskStatusResponse(**state.to_public())

    # після перезапуску сервера пам'ять порожня — звіт ще доступний на диску
    if _report_path(settings, task_id).exists():
        return TaskStatusResponse(
            task_id=task_id, status="done", stage="done", message="Готово (відновлено з диску)"
        )
    raise HTTPException(404, "Задачу не знайдено.")


@router.get("/report/{task_id}")
def report(task_id: str, settings: Settings = Depends(get_settings)) -> dict:
    path = _report_path(settings, task_id)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))

    state = tasks.get(task_id)
    if state is not None and state.status in ("queued", "running"):
        raise HTTPException(409, "Аналіз ще виконується — спробуйте пізніше.")
    if state is not None and state.status == "error":
        raise HTTPException(422, state.error or "Аналіз завершився помилкою.")
    raise HTTPException(404, "Звіт не знайдено.")


# ---------- допоміжне ----------


def _check_upload(filename: str, data: bytes, settings: Settings) -> None:
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            413, f"Файл більший за {settings.max_upload_mb} МБ — обмеження MVP."
        )
    if not data or not data.strip():
        raise HTTPException(422, "Файл порожній.")
    if extension_of(filename) not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            422,
            f"Непідтримуваний формат. Підтримуються: {', '.join(SUPPORTED_EXTENSIONS)}.",
        )


def _report_path(settings: Settings, task_id: str):
    reports_dir = settings.storage_dir / "reports"
    return reports_dir / f"{task_id}.json"
