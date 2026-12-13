"""Settings shared by the API and future scientific components."""

from pathlib import Path
from typing import Annotated

from pydantic import Field, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HELIOGUARD_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    application_name: str = "HELIOGUARD"
    environment: str = "development"
    offline_demo: bool = False
    forecast_horizon_hours: PositiveInt = 24
    feature_windows_minutes: tuple[PositiveInt, ...] = (15, 60, 360, 1440, 4320)
    ledger_path: Path = Path("data/processed/helioguard.sqlite3")
    replay_context_hours: Annotated[int, Field(gt=0, le=168)] = 72
    allowed_origins: tuple[str, ...] = ()
    web_root: Path | None = None
    warning_preview_path: Path | None = None
    warning_preview_sha256: str | None = None
    upload_forecast_enabled: bool = False
    upload_forecast_manifest_path: Path | None = None
    upload_forecast_manifest_sha256: str | None = None
