import pytest
from fastapi.testclient import TestClient

from helioguard.api import create_app, settings


@pytest.fixture
def client(tmp_path):
    config = settings.model_copy(update={"ledger_path": tmp_path / "ledger.sqlite", "web_root": None})
    with TestClient(create_app(config)) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_project_info(client):
    response = client.get("/api/v1/info")
    assert response.status_code == 200
    info = response.json()
    assert info["application"] == settings.application_name
    assert info["api_version"] == "v1"
    assert info["environment"] == settings.environment
    assert info["stage"] == "foundation"
    assert info["forecast_horizon_hours"] == settings.forecast_horizon_hours


def test_science_status(client):
    response = client.get("/api/v1/status")
    assert response.status_code == 200
    assert response.json() == {
        "application": settings.application_name,
        "stage": "foundation",
        "forecasting": "not_initialized",
        "data_pipeline": "not_initialized",
        "feature_engineering": "not_initialized",
        "calibration": "not_initialized",
        "explainability": "not_initialized",
        "evaluation": "not_initialized",
    }


def test_api_documentation(client):
    assert client.get("/docs").status_code == 200
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert set(response.json()["paths"]) == {
        "/health",
        "/api/v1/info",
        "/api/v1/status",
        "/api/v1/observations",
        "/api/v1/forecasts/latest",
        "/api/v1/forecast-lab",
        "/api/v1/forecasts",
        "/api/v1/live-history/{run_id}",
        "/api/v1/cases/{slug}",
        "/api/v1/cases/{slug}/briefing",
        "/api/v1/cases/{slug}/research-policy",
        "/api/v1/warning-preview",
        "/api/v1/replays/{run_id}",
        "/api/v1/verification/{run_id}",
        "/api/v1/upload-forecast",
    }


def test_latest_forecast_has_explicit_empty_state(client):
    response = client.get("/api/v1/forecasts/latest")
    assert response.status_code == 200
    assert response.json() == {
        "schema_version": "0",
        "forecast": None,
        "empty_reason": "no_forecast",
    }


def test_offline_demo_withholds_live_forecast(client, tmp_path):
    config = settings.model_copy(update={
        "ledger_path": tmp_path / "offline.sqlite",
        "web_root": None,
        "offline_demo": True,
    })
    with TestClient(create_app(config)) as offline:
        response = offline.get("/api/v1/forecasts/latest")

    assert response.status_code == 200
    assert response.json() == {
        "schema_version": "0",
        "forecast": None,
        "empty_reason": "no_forecast",
        "offline_demo": True,
    }


def test_observations_reject_unbounded_or_invalid_ranges(client):
    invalid = client.get(
        "/api/v1/observations",
        params={"start": "2026-01-01T00:00:00Z", "end": "2026-01-10T00:00:00Z"},
    )
    assert invalid.status_code == 422

    malformed = client.get(
        "/api/v1/observations",
        params={"start": "not-a-time", "end": "2026-01-01T00:00:00Z"},
    )
    assert malformed.status_code == 422
