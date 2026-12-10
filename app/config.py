"""Runtime settings, read from the environment."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        protected_namespaces=(),
    )

    database_url: str = "sqlite:///./data/app.db"
    log_level: str = "INFO"
    model_path: Path = Path("models/late_delivery.joblib")
    metrics_path: Path = Path("models/metrics.json")


@lru_cache
def get_settings() -> Settings:
    return Settings()
