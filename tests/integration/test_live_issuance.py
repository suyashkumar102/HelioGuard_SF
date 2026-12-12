"""Synthetic runtime tests for availability, artifact compatibility and alert persistence."""

from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path

import numpy as np

from helioguard.calibration.sigmoid import SigmoidMap
from helioguard.data.receipts import read_receipts, record_capture, snapshot_from_receipts
from helioguard.data.records import IssueContext
from helioguard.data.snapshots import InputSnapshot
from helioguard.data.xrs import LIVE_PRODUCT, Capture, Observation
from helioguard.features import FeatureSpec
from helioguard.features.temporal import LIVE, LOOKBACK, SPEC as TEMPORAL_SPEC, minute_features
from helioguard.models.bundle import VerifiedBundle
from helioguard.models.live_transfer import SOURCE_XRS_FEATURES
from helioguard.service.issuance import RiskPolicy, issue_from_features
from helioguard.service import live
from helioguard.service.live import LIVE_RUN_ID, issue_live_from_ledger
from helioguard.service.storage import Ledger


AT = datetime(2026, 1, 10, 12, tzinfo=UTC)
SPEC_PATH = Path(__file__).parents[2] / "configs/data/feature-v0.json"
SPEC = FeatureSpec.model_validate_json(SPEC_PATH.read_bytes())
SPEC = SPEC.model_copy(update={"features": SPEC.features[:1]})


def fill_hour(ledger, cutoff, *, feed_delay=0):
    rows = []
    for minute in range(15):
        bucket = cutoff - timedelta(minutes=minute + feed_delay)
        rows.append(Observation(
            product_id=LIVE_PRODUCT, satellite_id="GOES-18", band="xrs_b",
            sample_at_utc=bucket - timedelta(minutes=1), bucket_end_utc=bucket, available_at_utc=bucket,
            availability_basis="observed", flux_w_m2=1e-7, raw_ref="synthetic-runtime-fixture",
        ))
    ledger.ingest_observations("live", rows)


def fixture_bundle():
    return VerifiedBundle(
        bundle_id="synthetic-runtime-bundle", feature_schema_id=SPEC.feature_schema_id,
        quality_policy_id=SPEC.policy.quality_policy_id, feature_names=SPEC.feature_names,
        information_cutoff=AT - timedelta(days=1), fit_complete_at_utc=AT - timedelta(hours=2),
        supported_quality_states=frozenset({"normal"}), constant=None, coefficients=(1,),
        impute=(-7,), centers=(-7,), scales=(1,), groups=("xrs_b",), intercept=0,
        calibrator=SigmoidMap(1, 0),
    )


def test_retrospective_bundle_cannot_serve_a_live_forecast(tmp_path):
    with closing(Ledger()) as ledger:
        fill_hour(ledger, AT)
        record = issue_live_from_ledger(ledger, issue_at=AT, spec=SPEC, capture_root=tmp_path,
                                        bundle=replace(fixture_bundle(), scope="hindcast_only"))
        assert record["reason"] == "research_only_artifact"
        assert record["probability"] is None and record["risk_level"] is None


def test_experimental_issuance_gates_features_receipts_and_activity():
    bundle = replace(fixture_bundle(), scope="experimental_live", source=LIVE,
                     feature_schema_id=TEMPORAL_SPEC.feature_schema_id, quality_policy_id=TEMPORAL_SPEC.policy.quality_policy_id,
                     feature_names=SOURCE_XRS_FEATURES, coefficients=(.1,) * 9, groups=("xrs_b",) * 9,
                     impute=(0,) * 9, centers=(0,) * 9, scales=(1,) * 9, supported_quality_states=frozenset({"degraded"}),
                     compatibility_sha256="synthetic-report", compatible_from_utc=AT, experimental_quiet_only=True,
                     xrs_persistence=(.25, .75))
    short = np.full(LOOKBACK, np.nan)
    long = np.full(LOOKBACK, 1e-7)
    run = live.EXPERIMENTAL_RUN_ID
    with closing(Ledger()) as ledger:
        ledger.register_run(run, "goes_m1_onset_24h", "archive")

        def issue(hour, *, band=long, observed=True, missing=False):
            stamp = AT + timedelta(hours=hour, seconds=20)
            ctx = IssueContext(issue_id=f"test-{hour}", nominal_issue_at_utc=stamp.replace(second=0),
                               issued_at_utc=stamp, input_cutoff_utc=stamp)
            snapshot = InputSnapshot(snapshot_id="synthetic", source_manifest_id="test",
                                     availability_basis="observed" if observed else "reconstructed", observations=())
            features = minute_features(short, band, ctx, snapshot.snapshot_id, source=LIVE)
            if missing:
                features = features.model_copy(update={"values": dict(features.values, peak_1h=None)})
            return issue_from_features(ledger, issue=ctx, run_id=run, mode="live", feature=features,
                                       spec=TEMPORAL_SPEC, bundle=bundle, snapshot=snapshot)

        assert issue(-1)["reason"] == "compatibility_evidence_unavailable"
        on_time = issue(0)
        assert on_time["probability"] is not None and on_time["baseline"]["probability"] == .25
        assert on_time["risk_level"] is None and on_time["explanation"]["contributions"]
        assert issue(1, observed=False)["reason"] == "compatibility_evidence_unavailable"
        assert issue(2, missing=True)["reason"] == "missing_model_inputs"
        strong = long.copy()
        strong[-100] = 1.1e-5
        assert issue(3, band=strong)["reason"] == "unverified_excursion_regime"


def test_repeated_capture_preserves_two_receipt_clocks(tmp_path):
    for stamp in (AT, AT + timedelta(minutes=1)):
        record_capture(tmp_path, Capture("fixture", b"[]", stamp))
    assert len(list(tmp_path.glob("*.json"))) == 1
    assert len(list((tmp_path / "receipts").glob("*.json"))) == 2


def test_polls_continue_after_issue_and_outage_survives_restart(tmp_path, monkeypatch):
    current = AT + timedelta(minutes=2)
    sample = dict(satellite=18, time_tag=AT.isoformat(), energy="0.1-0.8nm", electron_contaminaton=False)
    event = dict(type="XRA", observatory="G18", begin_datetime=(AT - timedelta(hours=1)).isoformat())
    flux, flare_class = 1e-7, "C9.9"

    def fetch_xrs(**kwargs):
        if flux is None:
            raise OSError("synthetic outage")
        return Capture("fixture:xrs", json.dumps([dict(sample, flux=flux)]).encode(), current)

    def fetch_events(url):
        return Capture(url, json.dumps([dict(event, particulars1=flare_class)]).encode(), current)

    def tick(ledger):
        return live.poll_once(ledger, SPEC, capture_root=tmp_path, clock=lambda: current)

    monkeypatch.setattr(live, "fetch_swpc", fetch_xrs)
    monkeypatch.setattr(live, "fetch_capture", fetch_events)
    db = tmp_path / "runtime.sqlite"
    with closing(Ledger(db)) as ledger:
        first, errors = tick(ledger)
        assert not errors and first["probability"] is None
        flux, flare_class = 2e-7, "M1.2"
        current += timedelta(minutes=2)
        corrected, errors = tick(ledger)
        assert not errors and corrected == first
    with closing(Ledger(db)) as ledger:
        flux = None
        current += timedelta(minutes=1)
        after, errors = tick(ledger)
        assert after == first and errors == ["synthetic outage"]
        assert len(ledger.forecast_history(run_id=LIVE_RUN_ID)) == 1
    assert len(read_receipts(tmp_path, through=current)) == 5
    outage = json.loads(next((tmp_path / "poll_failures").glob("*.json")).read_bytes())
    assert outage["coverage_state"] == "unknown" and outage["reason"] == "feed_unavailable"
    snapshot = snapshot_from_receipts(tmp_path, through=current)
    assert [row.flux_w_m2 for row in snapshot.observations] == [1e-7, 2e-7]
    assert [(row.revision, row.reported_class) for row in snapshot.events] == [(0, "C9.9"), (1, "M1.2")]


def test_live_distinguishes_empty_stale_and_missing_artifact_and_keeps_snapshot(tmp_path):
    with closing(Ledger(tmp_path / "runtime.sqlite")) as ledger:
        def issue(at):
            return issue_live_from_ledger(ledger, issue_at=at, spec=SPEC, bundle=None, capture_root=tmp_path)

        empty = issue(AT - timedelta(hours=2))
        assert empty["availability"] == "unavailable" and empty["reason"] == "insufficient_coverage"
        fill_hour(ledger, AT - timedelta(hours=1), feed_delay=21)
        stale = issue(AT - timedelta(hours=1))
        assert stale["availability"] == "unavailable" and stale["reason"] == "stale_observations"
        fill_hour(ledger, AT)
        missing = issue(AT)
        assert missing["reason"] == "missing_artifact" and missing["probability"] is None
        original = tmp_path / "snapshots" / (missing["snapshot_id"].split(":")[1] + ".json")
        assert original.exists()
        retry = issue_live_from_ledger(ledger, issue_at=AT + timedelta(minutes=3), spec=SPEC,
                                       bundle=fixture_bundle(), capture_root=tmp_path)
        assert retry == missing


def test_validated_policy_waits_for_confirmation_and_deduplicates_after_restart(tmp_path):
    path = tmp_path / "runtime.sqlite"
    bundle = fixture_bundle()
    policy = RiskPolicy(policy_id="synthetic-policy", bundle_id=bundle.bundle_id, validation_id="synthetic-validation",
                        frozen_at_utc=AT - timedelta(hours=1), moderate=.2, high=.4, critical=.8,
                        confirmation_issues=2, cooldown_hours=3)

    def issue(ledger, at, artifact):
        fill_hour(ledger, at)
        return issue_live_from_ledger(ledger, issue_at=at, spec=SPEC, bundle=artifact,
                                      capture_root=tmp_path, policy=policy)

    with closing(Ledger(path)) as ledger:
        result = issue(ledger, AT, replace(bundle, fit_complete_at_utc=AT + timedelta(hours=2)))
        assert result["reason"] == "bundle_vintage"
        first = issue(ledger, AT + timedelta(hours=1), bundle)
        assert first["risk_level"] == "high" and first["probability"] == .5
        assert ledger.advisories_at([first["forecast_id"]], AT + timedelta(hours=1)) == []
        second = issue(ledger, AT + timedelta(hours=2), bundle)
    with closing(Ledger(path)) as ledger:
        third = issue(ledger, AT + timedelta(hours=3), bundle)
        forecasts = ledger.forecast_history(run_id=LIVE_RUN_ID)
        ids = [record["forecast_id"] for record in forecasts]
        alerts = ledger.advisories_at(ids, AT + timedelta(hours=3))
        assert [alert["forecast_id"] for alert in alerts] == [second["forecast_id"]]
        assert alerts[0]["triggered_at_utc"] == second["issued_at_utc"]
        assert third["risk_level"] == "high"
