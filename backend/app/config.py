from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_", env_file=".env")

    # Ліміти парсингу (розділ 4.1 плану)
    max_rows: int = 500_000
    max_columns: int = 200
    preview_rows: int = 100
    max_upload_mb: int = 50

    # Зберігання завантажених файлів і звітів
    storage_dir: Path = Path("storage")

    # LLM (етап 4). На CPU 7B-модель генерує наратив 4-7 хв, тому таймаут щедрий
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    llm_timeout_s: int = 600
    llm_temperature: float = 0.3
    llm_max_retries: int = 3
    # український наратив не вміщається у менше (700 обрізало JSON на живому тесті)
    llm_num_predict: int = 1200

    # Allowed CORS origins (comma-separated; override for production)
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
