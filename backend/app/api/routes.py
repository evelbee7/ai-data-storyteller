from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app import __version__
from app.api.schemas import HealthResponse, UploadResponse
from app.config import Settings, get_settings
from app.core.facts import compute_facts
from app.core.parser import ParseLimits, ParsingError, parse_table

router = APIRouter(prefix="/api", tags=["api"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", version=__version__)


@router.post("/upload", response_model=UploadResponse)
async def upload(
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
) -> UploadResponse:
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            413, f"Файл більший за {settings.max_upload_mb} МБ — обмеження MVP."
        )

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


@router.post("/analyze")
def analyze() -> dict:
    raise HTTPException(
        501,
        "Конвеєр analyze (facts → LLM → звіт) — етап 5 за планом.",
    )


@router.get("/status/{task_id}")
def status(task_id: str) -> dict:
    raise HTTPException(501, "Полінг статусу задачі — етап 5 за планом.")
