"""Application configuration.

Exposes a typed `Settings` object, the single access point for config.

Two tiers:
- Environment (`.env`): credentials and per-deployment values only.
- Code (`app.core.constants`): everything else (names, limits, counters,
  timeouts). Exposed here as read-only properties so env vars cannot
  override them.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.core import constants


class Settings(BaseSettings):
    """Typed application settings.

    Fields are read from the environment (case-insensitive) and from a
    `.env` file if present. Unknown keys in `.env` are ignored, so a stale
    `APP_NAME=` in `.env` has no effect: constants live in code.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    env: str = "development"
    debug: bool = False
    cors_origins: Annotated[list[str], NoDecode] = ["*"]
    database_url: str = ""

    @property
    def app_name(self) -> str:
        return constants.APP_NAME

    @property
    def host(self) -> str:
        return constants.HOST

    @property
    def port(self) -> int:
        return constants.PORT

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value: object) -> object:
        """Allow a comma-separated string for `CORS_ORIGINS` env vars."""

        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


# Single settings instance used across the app
settings = Settings()


__all__ = ["Settings", "settings"]
