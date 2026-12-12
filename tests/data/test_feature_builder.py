from datetime import UTC, datetime, timedelta
import json
from pathlib import Path

import pytest

from helioguard.data.records import IssueContext
from helioguard.data.scenarios import Scenario, apply_scenario
from helioguard.data.snapshots import InputSnapshot, build_snapshot
from helioguard.data.xrs import LIVE_PRODUCT, Observation
from helioguard.features import FeatureSpec, build_issue_features


START = datetime(2026, 12, 9, 10, tzinfo=UTC)
MIN = timedelta(minutes=1)
SOURCE = (LIVE_PRODUCT, "GOES-18")
FIXTURE = Path(__file__).parents[2] / "docs/team/fixtures/science_v0.json"


def spec(source=SOURCE, *, ratio=False):
    features = [
        {"name": "last", "statistic": "last_w_m2", "unit": "W/m2"},
        {"name": "slope", "statistic": "slope_dex_per_minute", "window_minutes": 5, "unit": "dex/min"},
        {"name": "coverage", "statistic": "coverage_b", "window_minutes": 5, "unit": "fraction"},
        {"name": "gap", "statistic": "gap_b_minutes", "window_minutes": 5, "unit": "min"},
    ]
    if ratio:
        features.append({"name": "ratio", "statistic": "paired_log10_ratio", "window_minutes": 5, "unit": "dex"})
    return FeatureSpec.model_validate({
        "feature_schema_id": "fixture-xrs", "quiet_lookback_hours": 24, "features": features,
        "policy": {"quality_policy_id": "fixture-policy", "approved_sources": [source],
                   "quality_window_minutes": 5, "minimum_coverage": .6, "normal_coverage": 1,
                   "normal_gap_minutes": 0, "maximum_age_minutes": 3, "window_gap_fraction": .4},
    })


def observation(offset, *, band="xrs_b", value=None, available=None, satellite="GOES-18", flags=()):
    sample = START + offset * MIN
    received = available or sample + MIN
    return Observation(product_id=LIVE_PRODUCT, satellite_id=satellite, band=band, sample_at_utc=sample,
                       bucket_end_utc=sample + MIN, available_at_utc=received, first_seen_at_utc=received,
                       availability_basis="observed", flux_w_m2=value if value is not None else 10 ** (-6 + offset / 10),
                       quality_flags=flags, raw_ref=f"fixture-{satellite}-{band}-{offset}")


def issue(cutoff=START):
    return IssueContext(issue_id=cutoff.isoformat(), nominal_issue_at_utc=cutoff,
                        issued_at_utc=cutoff, input_cutoff_utc=cutoff)


def snapshot(rows):
    return build_snapshot(rows, source_manifest_id="test")


def test_shared_miniature_feature_contract_and_quiet_history():
    fixture = json.loads(FIXTURE.read_bytes())
    sample = InputSnapshot.model_validate(fixture["input_snapshot"])
    expected = fixture["feature_example"]["row"]
    contract = FeatureSpec.model_validate({
        "feature_schema_id": expected["feature_schema_id"], "quiet_lookback_hours": 24, "window_delay_minutes": 1,
        "policy": {"quality_policy_id": expected["quality_policy_id"],
                   "approved_sources": [["fixture-goes-xrs", "fixture-sat"]], "quality_window_minutes": 1,
                   "minimum_coverage": 1, "normal_coverage": 1, "normal_gap_minutes": 0,
                   "maximum_age_minutes": 3, "window_gap_fraction": 0},
        "features": [{"name": "xrs_b_last_w_m2", "statistic": "last_w_m2", "unit": "W/m2"}],
    })
    row = build_issue_features(sample, IssueContext.model_validate(fixture["issue_context"]), contract)
    wire = row.model_dump(mode="json")
    assert {key: value for key, value in wire.items() if key != "quality"} == {
        key: value for key, value in expected.items() if key != "quality"}
    assert {key: wire["quality"][key] for key in expected["quality"]} == expected["quality"]


def test_future_spikes_late_correction_and_roundtrip_preserve_issue_features():
    normal = [observation(offset) for offset in range(-5, 0)]
    correction = observation(-1, value=.05, available=START + 2 * MIN)
    future = observation(0, value=.1)
    base = build_issue_features(snapshot(normal), issue(), spec())
    extended = snapshot((correction, future, *reversed(normal)))
    extended_row = build_issue_features(extended, issue(), spec())
    assert base.model_dump(exclude={"snapshot_id"}) == extended_row.model_dump(exclude={"snapshot_id"})
    assert base.values["slope"] == pytest.approx(.1)
    assert base.quality.state == "normal" and base.quiet_at_issue is None
    replay = InputSnapshot.model_validate_json(extended.model_dump_json())
    assert build_issue_features(replay, issue(), spec()) == extended_row
    assert build_issue_features(extended, issue(START + 2 * MIN), spec()).values["last"] == .1


def test_window_gap_is_reported_and_latest_bad_correction_does_not_fall_back():
    rows = [observation(offset) for offset in (-5, -3, -2, -1)]
    earlier = observation(-1).model_copy(update={"available_at_utc": START - MIN / 2, "first_seen_at_utc": START - MIN / 2})
    rows = [*rows[:-1], earlier, observation(-1, flags=("bad_data",))]
    result = build_issue_features(snapshot(rows), issue(), spec())
    assert result.quality.state == "degraded"
    assert result.values["last"] == rows[2].flux_w_m2
    assert result.values["coverage"] == .6 and result.values["gap"] == 1


def test_switch_resets_segment_and_does_not_use_older_approved_rows():
    old = [observation(offset) for offset in range(-5, -1)]
    replacement = observation(-1, satellite="GOES-19")
    switched = build_issue_features(snapshot((*old, replacement)), issue(), spec())
    assert switched.quality.state == "unavailable" and switched.quality.reasons == ("unsupported_source",)
    assert switched.quality.source_changed and switched.quality.coverage_by_band["xrs_b"] is None
    returned = build_issue_features(snapshot((*old, replacement, observation(0))), issue(START + MIN), spec())
    assert returned.quality.coverage_by_band["xrs_b"] == .2 and returned.values["last"] is None


def test_paired_ratio_is_gated_by_source_and_matched_minutes():
    both = [observation(offset, band=band) for offset in range(-5, 0) for band in ("xrs_a", "xrs_b")]
    gated = spec(ratio=True)
    enabled = gated.model_copy(update={"policy": gated.policy.model_copy(update={"paired_sources": (SOURCE,)})})
    assert build_issue_features(snapshot(both), issue(), gated).values["ratio"] is None
    assert build_issue_features(snapshot(both), issue(), enabled).values["ratio"] == 0
    missing = [row for row in both if row.band == "xrs_b"]
    assert build_issue_features(snapshot(missing), issue(), enabled).values["ratio"] is None


def test_controlled_delay_and_dropout_preserve_provenance_and_recover():
    base = snapshot([observation(offset) for offset in range(-5, 4)])
    delay = Scenario(name="delay-b", kind="delay", band="xrs_b", start_at_utc=START - 3 * MIN,
                     end_at_utc=START, delay_minutes=3)
    delayed = apply_scenario(base, delay)
    shifted = next(row for row in delayed.observations if row.sample_at_utc == START - MIN)
    original = next(row for row in base.observations if row.sample_at_utc == shifted.sample_at_utc)
    assert shifted.raw_ref == original.raw_ref and shifted.first_seen_at_utc == original.first_seen_at_utc
    assert shifted.bucket_end_utc == original.bucket_end_utc and shifted.available_at_utc == original.available_at_utc + 3 * MIN
    assert build_issue_features(delayed, issue(), spec()).quality.state == "unavailable"
    assert build_issue_features(delayed, issue(START + 3 * MIN), spec()).quality.state == "normal"
    assert delayed == apply_scenario(base, delay)
    removed = Scenario(name="full-drop", kind="drop", start_at_utc=START - 5 * MIN, end_at_utc=START + 4 * MIN)
    empty = apply_scenario(base, removed)
    assert empty.observations == () and build_issue_features(empty, issue(), spec()).quality.state == "unavailable"
