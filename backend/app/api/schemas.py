"""Pydantic-схеми API-відповідей (запити — UploadFile, тому окремі моделі не потрібні)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.core.parser import ParsedTable


class ColumnOut(BaseModel):
    name: str
    role: str
    dtype: str
    missing_pct: float
    unique_count: int


class UploadResponse(BaseModel):
    filename: str
    encoding: str | None
    n_rows: int
    n_columns: int
    duplicate_rows: int
    warnings: list[str] = Field(default_factory=list)
    columns: list[ColumnOut]
    preview: list[dict]
    facts: dict = Field(default_factory=dict)

    @classmethod
    def from_table(
        cls, table: ParsedTable, preview_rows: int, facts: dict | None = None
    ) -> UploadResponse:
        return cls(
            filename=table.filename,
            encoding=table.encoding,
            n_rows=table.n_rows_source,
            n_columns=len(table.columns),
            duplicate_rows=table.duplicate_rows,
            warnings=table.warnings,
            columns=[ColumnOut(**vars(c)) for c in table.columns],
            preview=table.preview(preview_rows),
            facts=facts or {},
        )


class HealthResponse(BaseModel):
    status: str
    version: str


class AnalyzeAccepted(BaseModel):
    task_id: str
    status: str = "queued"
    status_url: str


class TaskStatusResponse(BaseModel):
    task_id: str
    filename: str | None = None
    status: str
    stage: str | None = None
    message: str | None = None
    elapsed_s: float | None = None
    created_at: str | None = None
