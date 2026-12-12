from datetime import UTC, datetime, timedelta
import json
from pathlib import Path

import pytest

from helioguard.data.snapshots import InputSnapshot, build_snapshot, measure_coverage
from helioguard.data.xrs import Capture, XRSError, read_swpc


START = datetime(2026, 12, 10, 12, tzinfo=UTC)
MIN = timedelta(minutes=1)


def poll(received, *, flux=1e-7, satellite=18, sample=START):
    body = json.dumps([{"time_tag": sample.isoformat(), "satellite": satellite, "energy": "0.1-0.8nm",
                        "electron_contaminaton": False, "flux": flux}]).encode()
    return read_swpc(Capture("https://example.test/xrs", body, received))[0]


def test_repeated_and_out_of_order_polls_keep_first_seen_and_visible_revision():
    early = poll(START + 2 * MIN)
    duplicate = poll(START + 3 * MIN)
    correction = poll(START + 4 * MIN, flux=4e-7)
    restored = poll(START + 5 * MIN)
    rows = (correction, restored, duplicate, early, early)
    snapshot = build_snapshot(rows, source_manifest_id="pilot")
    assert snapshot == build_snapshot(reversed(rows), source_manifest_id="pilot")
    assert snapshot.model_dump(mode="json")["observations"][0]["sample_at_utc"] == "2026-12-10T12:00:00Z"
    assert [row.revision for row in snapshot.observations] == [0, 1, 2]
    before = snapshot.eligible_observations(START + 3 * MIN)
    assert before == (early,)
    assert snapshot.eligible_observations(START + 4 * MIN)[0].flux_w_m2 == 4e-7
    assert snapshot.eligible_observations(START + 5 * MIN)[0].flux_w_m2 == early.flux_w_m2


def test_bucket_closure_and_availability_are_separate_gates():
    first = poll(START + timedelta(seconds=30))
    snapshot = build_snapshot([first], source_manifest_id="pilot")
    assert not snapshot.eligible_observations(first.available_at_utc)
    assert snapshot.eligible_observations(first.bucket_end_utc) == (first,)


def test_shared_contract_cutoff_excludes_late_band_and_revision():
    path = Path(__file__).parents[2] / "docs/team/fixtures/science_v0.json"
    fixture = json.loads(path.read_text(encoding="utf-8"))
    snapshot = InputSnapshot.model_validate(fixture["input_snapshot"])
    rows = snapshot.eligible_observations(datetime.fromisoformat(fixture["issue_context"]["input_cutoff_utc"]))
    assert rows == snapshot.observations[:2]


def test_missing_band_gaps_and_sensor_switch_keep_sources_separate():
    first = poll(START + 2 * MIN)
    replacement = poll(START + 5 * MIN, satellite=19, sample=START + 3 * MIN)
    selected = build_snapshot([first, replacement], source_manifest_id="pilot").eligible_observations(START + 5 * MIN)
    assert {row.satellite_id for row in selected} == {"GOES-18", "GOES-19"}
    with pytest.raises(ValueError, match="single product and satellite"):
        measure_coverage(selected, start=START, end=START + 4 * MIN)
    coverage = measure_coverage((first,), start=START, end=START + 4 * MIN)
    assert coverage["xrs_a"].present_minutes == 0 and coverage["xrs_a"].longest_missing_run_minutes == 4
    assert coverage["xrs_b"].present_minutes == 1 and coverage["xrs_b"].longest_missing_run_minutes == 3


def test_conflicting_rows_at_same_availability_are_rejected():
    received = START + 2 * MIN
    with pytest.raises(XRSError, match="Conflicting XRS measurements"):
        build_snapshot((poll(received), poll(received, flux=0)), source_manifest_id="pilot")
