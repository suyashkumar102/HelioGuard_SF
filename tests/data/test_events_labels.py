from datetime import UTC, datetime, timedelta
import json
from pathlib import Path

import pytest

from helioguard.data.development import _independent_peak, _label_version
from helioguard.data.events import AsOfEvent, merge_event_history, quiet_at_cutoff, read_edited_events
from helioguard.data.labels import CatalogEvent, build_outcome_label, read_noaa_composite
from helioguard.data.records import CoverageWindow, IssueContext, hourly_issues
from helioguard.data.snapshots import build_snapshot
from helioguard.data.xrs import Capture


HOUR = timedelta(hours=1)
START = datetime(2020, 1, 1, 12, tzinfo=UTC)
FIXTURE = Path(__file__).parents[2] / "docs/team/fixtures/science_v0.json"


def event(kind, event_id, onset, *, reported="M1.1", available=None, state="settled", revision=0, catalog="native"):
    return kind(event_id=event_id, catalog_id=catalog, onset_at_utc=onset, available_at_utc=available or onset,
                availability_basis="observed", reported_class=reported, activity_state=state, revision=revision)


def verification(issue, *, state="verified", catalog="native"):
    end = issue.issued_at_utc + 24 * HOUR
    return CoverageWindow(catalog_id=catalog, start_at_utc=issue.issued_at_utc, end_at_utc=end,
                          available_at_utc=end + HOUR / 2, state=state)


def test_shared_fixture_pending_verified_and_unverifiable_labels():
    fixture = json.loads(FIXTURE.read_bytes())
    case = fixture["label_cases"]
    issue = IssueContext.model_validate(fixture["issue_context"])
    coverage = verification(issue, catalog="fixture-catalog")
    events = [CatalogEvent.model_validate(row) for row in case["settled_event_candidates"]]
    pending = build_outcome_label(issue, events, coverage=coverage, label_version="fixture-label-01", as_of=START + 24 * HOUR)
    verified = build_outcome_label(issue, events, coverage=coverage, label_version="fixture-label-01", as_of=coverage.available_at_utc)
    assert pending.model_dump(mode="json") == case["pending_before_maturity"]
    assert verified.model_dump(mode="json") == case["verified_after_maturity"]
    next_issue = hourly_issues(START + HOUR, START + 2 * HOUR)[0].model_copy(update={"issue_id": "fixture-issue-02"})
    coverage = verification(next_issue, state="unknown", catalog="fixture-catalog")
    unknown = build_outcome_label(next_issue, (), coverage=coverage, label_version="fixture-label-01", as_of=coverage.available_at_utc)
    assert unknown.model_dump(mode="json") == case["unknown_coverage"]


def test_native_onset_grid_and_aliases_keep_multiple_onsets_distinct():
    issue, next_issue = hourly_issues(START, START + 2 * HOUR)
    peak_late = event(CatalogEvent, "a", START + 24 * HOUR, available=START + 24 * HOUR + HOUR / 4)
    duplicate = peak_late.model_copy(update={"event_id": "alias"})
    excluded_ongoing = event(CatalogEvent, "ongoing", START - HOUR, available=START + 2 * HOUR)
    at_issue = event(CatalogEvent, "left", START)
    second = event(CatalogEvent, "b", START + 3 * HOUR, reported="M1.0")
    before_threshold = event(CatalogEvent, "c", START + 2 * HOUR, reported="M0.9")
    unrelated = event(CatalogEvent, "external", START + 2 * HOUR, catalog="benchmark")
    events = [at_issue, excluded_ongoing, peak_late, peak_late, duplicate, second, before_threshold, unrelated]
    coverage = verification(issue)
    result = build_outcome_label(issue, events, coverage=coverage, label_version="v1", as_of=coverage.available_at_utc,
                                 aliases={"alias": "a"})
    assert result.y == 1 and result.event_ids == ("a", "b")
    coverage = verification(next_issue)
    negative = build_outcome_label(next_issue, [before_threshold, unrelated], coverage=coverage, label_version="v1",
                                   as_of=coverage.available_at_utc)
    assert negative.y == 0 and negative.event_ids == ()


def test_late_final_class_and_conflicting_latest_revisions():
    issue = hourly_issues(START, START + HOUR)[0]
    coverage = verification(issue)
    onset = START + HOUR
    initial = event(CatalogEvent, "a", onset, reported="C9.9", state="ongoing")
    final = event(CatalogEvent, "a", onset, available=START + 27 * HOUR, revision=1)
    before = build_outcome_label(issue, (final, initial), coverage=coverage, label_version="v1", as_of=coverage.available_at_utc)
    after = build_outcome_label(issue, (initial, final), coverage=coverage, label_version="v1", as_of=final.available_at_utc)
    conflict = final.model_copy(update={"reported_class": "C9.9"})
    uncertain = build_outcome_label(issue, (conflict, final), coverage=coverage, label_version="v1", as_of=final.available_at_utc)
    assert before.state == "pending" and before.y is None
    assert after.y == 1 and after.mature_at_utc == final.available_at_utc
    assert uncertain.state == "unverifiable" and uncertain.reason == "conflicting_event_revisions"


def test_revised_onset_outside_window_does_not_restore_an_old_revision():
    issue = hourly_issues(START, START + HOUR)[0]
    coverage = verification(issue)
    early = event(CatalogEvent, "a", START + HOUR)
    moved = event(CatalogEvent, "a", START, available=START + 4 * HOUR, revision=1)
    result = build_outcome_label(issue, (early, moved), coverage=coverage, label_version="v1", as_of=coverage.available_at_utc)
    assert result.y == 0


@pytest.mark.parametrize("corrected_onset", [START, START + 26 * HOUR])
def test_label_maturity_follows_the_visible_retraction(corrected_onset):
    issue = hourly_issues(START, START + HOUR)[0]
    coverage = verification(issue)
    initial = event(CatalogEvent, "a", START + HOUR)
    received = START + 50 * HOUR
    corrected = event(CatalogEvent, "a", corrected_onset, available=received, revision=1)
    unrelated = event(CatalogEvent, "elsewhere", START + 27 * HOUR, available=received + HOUR)
    events = [corrected, unrelated, initial]

    def label_at(cutoff, rows=events):
        return build_outcome_label(issue, rows, coverage=coverage, label_version="v1", as_of=cutoff)

    assert label_at(coverage.available_at_utc).y == 1
    assert label_at(coverage.available_at_utc).mature_at_utc == coverage.available_at_utc
    assert label_at(received + HOUR).y == 0
    assert label_at(received + HOUR).mature_at_utc == received
    conflict = corrected.model_copy(update={"onset_at_utc": START + 2 * HOUR})
    assert label_at(received, [*events, conflict]).state == "unverifiable"


def test_history_dedup_late_class_and_verification_window():
    onset = START - 2 * HOUR
    weak = event(AsOfEvent, "a", onset, reported="C9.1", state="ongoing")
    repeated = weak.model_copy(update={"available_at_utc": START - HOUR, "raw_ref": "another-capture"})
    strong = weak.model_copy(update={"reported_class": "M1.0", "available_at_utc": START + HOUR})
    history = merge_event_history((strong, repeated, weak))
    assert [row.revision for row in history] == [0, 1]
    assert quiet_at_cutoff(history, START, lookback=24 * HOUR, coverage_verified=True) is True
    assert quiet_at_cutoff(history, START, lookback=24 * HOUR, coverage_verified=False) is None
    assert quiet_at_cutoff(history, START + HOUR, lookback=24 * HOUR, coverage_verified=False) is False
    coverage = CoverageWindow(catalog_id="native", start_at_utc=START - 24 * HOUR, end_at_utc=START,
                              available_at_utc=START + HOUR, state="verified")
    snapshot = build_snapshot((), source_manifest_id="test", events=history, event_history_window=coverage)
    view = snapshot.event_history_view(start=START - 24 * HOUR, cutoff=START)
    assert view["event_history_coverage"] == "unknown" and len(view["events"]) == 1


def test_real_source_shapes_keep_preliminary_history_apart_from_verification():
    raw = Capture("edited.json", b'[{"type":"XRA","begin_datetime":"2020-01-01T11:00:00",'
                  b'"max_datetime":"2020-01-01T11:10:00","end_datetime":"2020-01-01T11:20:00",'
                  b'"observatory":"G18","particulars1":"C6.0"}]', START)
    history = read_edited_events(raw)[0]
    assert history.reported_class == "C6.0" and history.activity_state == "unknown"
    assert history.available_at_utc == START and history.raw_ref == raw.raw_ref
    csv_raw = Capture("catalog.csv", b"flare_id,start_time,time,end_time,flare_class,xrsb_irrad_source\n"
                      b"item,2020-01-01 11:00:00,2020-01-01 11:10:00,2020-01-01 11:20:00,M1.2,GOES-18\n", START)
    native = read_noaa_composite(csv_raw, catalog_id="versioned")[0]
    assert native.reported_class == "M1.2" and native.available_at_utc == START
    with pytest.raises(ValueError):
        build_snapshot((), source_manifest_id="test", events=(native,))


def test_active_peak_audit_requires_a_different_instrument_and_the_pinned_time_tolerance():
    flare = event(CatalogEvent, "peak", START, available=START + HOUR).model_copy(
        update={"peak_at_utc": START + HOUR / 2, "source_satellite": "GOES-16"},
    )
    minute = timedelta(minutes=1)
    readings = {flare.peak_at_utc + 2 * minute: 2e-5, flare.peak_at_utc + 3 * minute: 8e-5}
    assert _independent_peak(flare, readings, "GOES-18", 2) == 2e-5
    assert _independent_peak(flare, readings, "GOES-16", 2) is None
    assert _independent_peak(flare, readings, "GOES-18", 1) is None


def test_label_export_identity_changes_with_capture_receipt_or_verification_policy():
    source = Capture("catalog.csv", b"pinned", START)
    later = Capture("catalog.csv", b"pinned", START + HOUR)
    version = _label_version({"verification": "quiet"}, [source])
    assert version == _label_version({"verification": "quiet"}, [source])
    assert version != _label_version({"verification": "active"}, [source])
    assert version != _label_version({"verification": "quiet"}, [later])
