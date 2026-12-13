"""Regression checks for the default, label-free Forecast DNA source."""

import pytest

from helioguard.models.bundle import load_bundle
from helioguard.service.forecast_lab import MANIFEST, MANIFEST_SHA256, _checkpoint_rows, _scenarios
from helioguard.service.research_risk import RISK_CUTS


def test_scenarios_rebuild_from_the_local_checkpoint():
    rows = _checkpoint_rows()
    assert len(rows) == 153
    assert rows[0]["input_cutoff_utc"] == "2025-08-01T12:00:00Z"
    assert rows[-1]["input_cutoff_utc"] == "2025-12-31T12:00:00Z"
    assert all("label" not in row and "outcome" not in row for row in rows)
    model = load_bundle(MANIFEST, expected_sha256=MANIFEST_SHA256)
    issued = {"availability": "available", "calibration_state": "validated"}
    scenarios, support, reason = _scenarios(None, model, {"probability": .10}, issued, RISK_CUTS)
    assert reason is None and support >= len(scenarios) == 7
    assert len({item["id"] for item in scenarios}) == 7
    for item in scenarios:
        assert item["change_pp"] == pytest.approx((item["probability"] - .10) * 100)
        assert item["crosses_research_threshold"] == (item["probability"] >= RISK_CUTS[1])
        assert len(item["features"]) == len(model.feature_names)
        assert item["risk"]["level"] != "unavailable"


def test_explicit_archive_fails_closed_on_checksum_mismatch(tmp_path):
    path = tmp_path / "issues.jsonl"
    path.write_text('{"issue":{"issued_at_utc":"2025-07-31T00:00:00Z"}}')
    scenarios, support, reason = _scenarios(path, None, {}, {}, RISK_CUTS)
    assert not scenarios and not support
    assert "could not be verified" in reason
