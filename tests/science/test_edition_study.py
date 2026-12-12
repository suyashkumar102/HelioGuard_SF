"""Offline fixtures exercise the edition clock and scientific training boundaries."""

from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("netCDF4")
pytest.importorskip("sklearn")

from helioguard.data.bulletins import read_daily_events
from helioguard.data.edition_study import CATALOG, Edition, MinuteTape, label_for, quiet_proxy, released_history
from helioguard.data.labels import CatalogEvent
from helioguard.data.records import hourly_issues
from helioguard.data.snapshots import InputSnapshot
from helioguard.data.xrs import MINUTE, Capture
from helioguard.evaluation.campaign import choose_mapping
from helioguard.evaluation import composite_check
from helioguard.evaluation.diagnostics import _confirmed
from helioguard.evaluation.splits import TimeBlock, build_manifest
from helioguard.features import build_issue_features
from helioguard.features.temporal import DELAY, LOOKBACK, SPEC, minute_features, window_end
from helioguard.models.experiment import fit_model
from helioguard.service.storage import Ledger


NOW = datetime(2024, 4, 15, 12, tzinfo=UTC)
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
ISSUE = hourly_issues(NOW, NOW + HOUR)[0]


def event(at, available):
    return CatalogEvent(event_id=f"test-{at:%Y%m%d%H%M}", catalog_id=CATALOG, onset_at_utc=at,
                        reported_class="M1.0", activity_state="settled", available_at_utc=available,
                        availability_basis="reconstructed")


def test_complete_edition_window_matures_only_after_both_releases():
    first = Edition(NOW + 4 * DAY, (event(NOW, NOW + 4 * DAY),), True)
    last = Edition(NOW + 5 * DAY, (event(NOW + DAY, NOW + 5 * DAY),), True)
    editions = {NOW.date(): first, (NOW + DAY).date(): last}
    assert label_for(ISSUE, editions, "version", last.available - MINUTE).state == "pending"
    result = label_for(ISSUE, editions, "version", last.available)
    assert result.y == 1 and result.event_ids == (last.events[0].event_id,)
    assert result.mature_at_utc == last.available
    editions.pop(NOW.date())
    assert label_for(ISSUE, editions, "version", last.available).y is None


def test_release_delays_and_unusable_editions_never_become_zero_history():
    day = NOW.date() - 4 * DAY
    earlier = event(NOW - 4 * DAY, NOW + MINUTE)
    editions = {day: Edition(NOW + MINUTE, (earlier,), True), day - DAY: Edition(NOW, (), False)}
    assert released_history(NOW, editions)[:2] == [None, None]
    assert released_history(NOW + MINUTE, editions)[:2] == [1, None]


def test_separate_xra_onsets_in_a_single_swpc_group():
    capture = Capture("fixture", b""":Product: 20240415events.txt
:Created: 2024 Apr 18 0357 UT
:Date: 2024 04 15
  18   1010  1014  1018  G16  5   XRA  1-8A  C4.1
  18   1120  1140  1155  G16  5   XRA  1-8A  M1.5
""", NOW + 5 * DAY)
    events = read_daily_events(capture, "2024-04-15", separate_onsets=True).events
    assert len({e.event_id for e in events}) == 2


def test_array_and_snapshot_parity_rejects_future_spikes_and_late_corrections():
    start = window_end(ISSUE) - LOOKBACK * MINUTE
    n = LOOKBACK + DELAY + 1
    tape = MinuteTape(start, np.full(n, 1e-8), np.linspace(1e-7, 4e-7, n), "fixture", {2024: "fixture"})
    a, b = tape.window(ISSUE)
    expected = minute_features(a, b, ISSUE, tape.snapshot_id)
    tape.b[LOOKBACK:] = 1e-2
    rows = list(tape.observations(start, NOW + MINUTE))
    old = rows[2 * LOOKBACK - 1]
    late = old.model_copy(update={"flux_w_m2": 1e-2, "available_at_utc": NOW + MINUTE, "revision": 1})
    snapshot = InputSnapshot(snapshot_id="fixture", source_manifest_id="fixture", availability_basis="reconstructed",
                             observations=tuple(rows + [late]))
    assert build_issue_features(snapshot, ISSUE, SPEC) == expected
    assert expected.quality.latest_age_minutes == DELAY and expected.quality.state == "normal"
    corrected = late.model_copy(update={"available_at_utc": NOW, "quality_flags": ("bad",)})
    current = snapshot.model_copy(update={"observations": tuple(rows + [corrected])})
    assert build_issue_features(current, ISSUE, SPEC).quality.latest_age_minutes == DELAY + 1


def test_stale_unavailable_and_proxy_quiet_preserve_unknowns():
    signal = np.full(LOOKBACK, 1e-7)
    assert quiet_proxy(signal, 72) is True
    signal[-5:] = np.nan
    assert quiet_proxy(signal, 72) is None
    row = minute_features(signal, signal, ISSUE, "fixture")
    assert row.quality.state == "unavailable" and "stale_observations" in row.quality.reasons
    assert all(value is None for value in row.values.values())
    assert row.quiet_at_issue is None


def test_audit_embargo_keeps_final_membership_blind(pilot):
    issues, labels, blocks, provenance = pilot
    final = blocks["final_test"]
    blocks["audit"] = final
    blocks["final_test"] = TimeBlock(final.end, final.end + 6 * DAY)
    extra = hourly_issues(final.end, final.end + HOUR)[0].model_dump(mode="json")
    class Blind(dict):
        def get(self, key, default=None):
            assert key != extra["issue_id"]
            return super().get(key, default)
    split = build_manifest([*issues.values(), extra], Blind(labels), blocks, provenance, embargo_hours=73)
    assert split.final_issue_ids == (extra["issue_id"],)
    assert split.excluded["train"]["feature_embargo"] > 0
    assert all(row.horizon_end + 73 * HOUR < blocks["train"].end for row in split.roles["train"])


def test_transform_is_training_only_and_outcomes_cannot_enter_feature_matrix():
    def row(value, label):
        return {"feature": {"values": {"last_b": value}}, "label": {"y": label}}
    train = [row(-7., 0), row(-6., 0), row(-5., 1), row(-4., 1)]
    model = fit_model("full_logit", train, 13, columns=("last_b",))
    assert model.medians[0] == -5.5
    alone = model.probabilities([row(None, 0)])
    assert model.probabilities([row(None, 1), row(8., 1)])[0] == pytest.approx(alone[0])
    with pytest.raises(ValueError, match="causal predictors"):
        fit_model("full_logit", train, 13, columns=("y",))


def test_calibration_needs_improvement_in_both_scores():
    name, _ = choose_mapping([0, 1, 0, 1], {"identity": [.2, .8, .2, .8], "bad": [.5] * 4})
    assert name == "identity"
    name, _ = choose_mapping([0, 1], {"identity": [.45, .6], "sigmoid": [.2, .9]})
    assert name == "sigmoid"


def test_confirmed_warning_uses_second_issue_clock_and_resets_at_missing_hours():
    rows = [{"issue": issue.model_dump(mode="json")} for issue in hourly_issues(NOW, NOW + 5 * HOUR)]
    kept = [rows[i] for i in (0, 2, 3, 4)]
    alerts = _confirmed(kept, [.9] * 4, .7)
    assert len(alerts) == 1 and alerts[0].confirmed_at == NOW + 3 * HOUR


def test_whole_research_publication_rolls_back_on_integrity_error():
    with closing(Ledger()) as ledger:
        with pytest.raises(ValueError):
            with ledger.transaction(write=True):
                ledger.register_run("fixture", ISSUE.target_id, "hindcast")
                ledger.issue(dict(ISSUE.model_dump(mode="json"), run_id="fixture", mode="hindcast",
                                  horizon_end_utc=(NOW + DAY).isoformat()))
                raise ValueError("score mismatch")
        assert ledger.run("fixture") is None
        assert ledger.forecast_history() == []


def test_late_verification_requires_another_satellite_at_the_reported_peak():
    flare = event(NOW + HOUR, NOW + 3 * DAY).model_copy(
        update={"source_satellite": "GOES-19", "peak_at_utc": NOW + 2 * HOUR}
    )
    flux = {name: np.full(1441, 1e-7) for name in ("GOES-18", "GOES-19")}
    flux["GOES-19"][120] = 2e-5
    flux["GOES-18"][123] = 2e-5
    assert composite_check._evidence(0, [flare], flux, NOW, 2) == "independent_peak_disagreement"
    flux["GOES-18"][118] = 1e-5
    assert composite_check._evidence(0, [flare], flux, NOW, 2) is None
    assert composite_check._evidence(0, [], flux, NOW, 2) == "strong_flux_without_new_onset"


def test_late_verification_checks_coverage_through_the_right_boundary():
    flux = {name: np.full(1441, 1e-7) for name in ("GOES-18", "GOES-19")}
    flux["GOES-19"][-1] = np.nan
    assert composite_check._evidence(0, [], flux, NOW, 2) is None
    flux["GOES-18"][-1] = np.nan
    assert composite_check._evidence(0, [], flux, NOW, 2) == "missing_dual_coverage"


def test_late_verification_refuses_changed_forecasts_before_reading_catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(composite_check, "OUTPUT", tmp_path)
    (tmp_path / "audit-predictions.jsonl").write_bytes(b"changed predictions")
    with pytest.raises(ValueError, match="frozen pre-verification"):
        composite_check.run()
