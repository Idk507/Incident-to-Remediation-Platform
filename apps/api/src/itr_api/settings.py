"""Validated application configuration."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and an optional .env file."""

    model_config = SettingsConfigDict(
        env_prefix="ITR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["development", "test", "staging", "production"] = "production"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: str = "sqlite+aiosqlite:///./itr-platform.db"
    cors_origins: list[str] = Field(default_factory=list)
    database_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    codex_workspace: str | None = None
    codex_timeout_seconds: float = Field(default=180, gt=1, le=900)
    codex_max_concurrent: int = Field(default=2, ge=1, le=8)


@lru_cache
def get_settings() -> Settings:
    """Return cached process settings."""
    return Settings()
