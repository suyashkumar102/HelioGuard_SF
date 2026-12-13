"""Settings shared by the API and future scientific components."""

from pathlib import Path
from typing import Annotated

from pydantic import Field, PositiveInt, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from helioguard.service.research_risk import RISK_CUTS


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
    forecast_lab_snapshot_dir: Path = Path("data/raw/p45-live-refit/snapshots")
    forecast_lab_scenario_source: Path | None = None
    forecast_lab_manifest_path: Path | None = None
    forecast_lab_manifest_sha256: str | None = None
    forecast_lab_compatibility_path: Path | None = None
    research_risk_cuts: tuple[float, float, float, float] = RISK_CUTS

    @field_validator("research_risk_cuts")
    @classmethod
    def ordered_research_cuts(cls, cuts):
        low, moderate, elevated, high = cuts
        if not 0 < low < moderate < elevated < high < 1:
            raise ValueError("Research risk cutoffs must be strictly increasing between 0 and 1")
        return cuts
