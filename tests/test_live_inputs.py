from datetime import UTC, datetime
from types import SimpleNamespace

from scripts import check_live_inputs


def test_check_live_inputs_reports_validated_runtime_identity(monkeypatch, tmp_path):
    monkeypatch.setattr(
        check_live_inputs,
        "load_experimental_bundle",
        lambda *args, **kwargs: SimpleNamespace(
            bundle_id="bundle-swpc",
            source=("noaa-swpc-goes-xrs-json", "GOES-18"),
            feature_schema_id="features-v1",
            quality_policy_id="quality-v1",
            compatibility_sha256="evidence-digest",
            compatible_from_utc=datetime(2026, 12, 1, tzinfo=UTC),
        ),
    )

    result = check_live_inputs.check(
        tmp_path / "bundle.json", "parent-digest", tmp_path / "compatibility.json", "evidence-digest",
    )

    assert result == {
        "availability": "available",
        "bundle_id": "bundle-swpc",
        "source": ["noaa-swpc-goes-xrs-json", "GOES-18"],
        "feature_schema_id": "features-v1",
        "quality_policy_id": "quality-v1",
        "compatibility_sha256": "evidence-digest",
        "compatible_from_utc": "2026-12-01T00:00:00+00:00",
    }
