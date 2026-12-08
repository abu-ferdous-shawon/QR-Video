from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
    )

    base_url: str
    database_url: str
    video_dir: Path
    storage_backend: str
    admin_token: SecretStr
    max_upload_bytes: int = Field(default=100 * 1024 * 1024, gt=0)
    env: str
