import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
DATA_ROOT = Path("/tmp/second_brain") if IS_VERCEL else (BASE_DIR / "data")


class Settings(BaseSettings):
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    embedding_model: str = "gemini-embedding-001"
    database_url: str = ""
    app_password: str = ""
    max_upload_mb: int = 200
    is_vercel: bool = IS_VERCEL
    tmp_dir: Path = DATA_ROOT / "tmp"
    db_path: Path = DATA_ROOT / "second_brain.db"
    notes_dir: Path = DATA_ROOT / "notes"

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
settings.tmp_dir.mkdir(parents=True, exist_ok=True)
settings.notes_dir.mkdir(parents=True, exist_ok=True)
