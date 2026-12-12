import pytest
from pydantic import ValidationError

from helioguard.config import Settings


def test_settings_read_dotenv_and_prefer_environment(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("HELIOGUARD_FEATURE_WINDOWS_MINUTES", raising=False)
    monkeypatch.setenv("HELIOGUARD_FORECAST_HORIZON_HOURS", "12")
    (tmp_path / ".env").write_text(
        "HELIOGUARD_FORECAST_HORIZON_HOURS=24\n"
        "HELIOGUARD_FEATURE_WINDOWS_MINUTES=[30,120]\n",
        encoding="utf-8",
    )

    settings = Settings()

    assert settings.forecast_horizon_hours == 12
    assert settings.feature_windows_minutes == (30, 120)


def test_settings_reject_nonpositive_horizon(monkeypatch):
    monkeypatch.setenv("HELIOGUARD_FORECAST_HORIZON_HOURS", "0")
    with pytest.raises(ValidationError, match="forecast_horizon_hours"):
        Settings(_env_file=None)
