from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./xgd-mail.db"
    app_secret_key: str = Field(default="change-me-in-production-use-a-long-random-secret", min_length=32)
    attachment_storage_dir: str = "storage/attachments"
    access_token_minutes: int = 30
    refresh_token_days: int = 14

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def attachment_storage_path(self) -> Path:
        return Path(self.attachment_storage_dir)


def build_settings(overrides: dict[str, object] | None = None) -> Settings:
    if not overrides:
        return Settings()
    return Settings(**overrides)
