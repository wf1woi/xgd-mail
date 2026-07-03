import os
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The insecure placeholder value shipped as the default secret key. Using it in
# a non-development environment is treated as a configuration error because it
# is used for both JWT signing and at-rest credential encryption.
INSECURE_DEFAULT_SECRET_KEY = "change-me-in-production-use-a-long-random-secret"


class Settings(BaseSettings):
    database_url: str = "sqlite:///./xgd-mail.db"
    app_secret_key: str = Field(default=INSECURE_DEFAULT_SECRET_KEY, min_length=32)
    attachment_storage_dir: str = "storage/attachments"
    access_token_minutes: int = 30
    refresh_token_days: int = 14

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("app_secret_key")
    @classmethod
    def reject_insecure_default_secret_key(cls, value: str) -> str:
        if value == INSECURE_DEFAULT_SECRET_KEY:
            environment = os.getenv("ENV", "development").lower()
            if environment in ("production", "staging"):
                raise ValueError(
                    "app_secret_key must be set to a secure, unique value in "
                    f"{environment} (the insecure default placeholder is not allowed)."
                )
        return value

    @property
    def attachment_storage_path(self) -> Path:
        return Path(self.attachment_storage_dir)


def build_settings(overrides: dict[str, object] | None = None) -> Settings:
    if not overrides:
        return Settings()
    return Settings(**overrides)
