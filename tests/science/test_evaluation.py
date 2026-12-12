from datetime import timedelta

import pytest

from helioguard.evaluation.metrics import compare, evaluate_development, probability_metrics, reliability
from helioguard.evaluation.quiet import ConfirmedWarning, QuietOnset, quiet_episode_report
from helioguard.evaluation.splits import TimeBlock, build_manifest, rolling_origin, utc
from helioguard.evaluation.verification import development_view, paired_brier_interval


def test_cutoffs_maturity_unknown_and_holdout_never_accessed(pilot):
    issues, labels, blocks, provenance = pilot

    class BlindLabels(dict):
        def get(self, key, default=None):
            assert not key.startswith("final_test")
            return super().get(key, default)

    first = build_manifest(issues.values(), BlindLabels(labels), blocks, provenance)
    second = build_manifest(reversed(tuple(issues.values())), BlindLabels(labels), blocks, provenance)
    assert first.to_dict() == second.to_dict()
    assert first.excluded["train"] == {"horizon_overlap": 1, "late_maturity": 1, "pending": 1}
    train = first.to_dict()["roles"]["train"]
    assert train["prevalence"] == 0.5 and train["eligible_count"] == 6 and train["verified_count"] == 4
    assert first.to_dict()["roles"]["final_test"]["sealed"] is True
    assert "prevalence" not in first.to_dict()["roles"]["final_test"]
    with pytest.raises(ValueError, match="pre-test"):
        evaluate_development(first, "final_test", {}, reference="climatology")


def test_rolling_origin_purges_windows_and_never_trains_on_calibration(splits):
    selection = splits.blocks["selection"]
    middle = selection.start + timedelta(days=3)
    folds = rolling_origin(splits, [TimeBlock(selection.start, middle), TimeBlock(middle, selection.end)])
    train, valid = folds[1]
    assert any(row.issue_id.startswith("selection") for row in train)
    assert all(row.mature_at < middle and row.horizon_end < middle for row in train)
    assert {row.issue_id for row in valid} == {"selection-3"}
    assert len(folds[0][1]) == 2


def test_metrics_match_intersection_preserve_coverage_and_report_undefined():
    scores = {"candidate": {"a": 0.1, "b": 0.8, "c": None, "d": 1},
              "climatology": dict.fromkeys("abcd", 0.5)}
    result = compare(dict(zip("abcd", [0, 1, 1, None])), scores, reference="climatology",
                     thresholds={"candidate": 0.5}, unavailable_reasons={"candidate": {"c": "missing_history"}})
    assert result["matched_issue_ids"] == ("a", "b")
    assert result["coverage"]["candidate"] == {"eligible_count": 4, "issued_count": 3,
                                                "verified_count": 2, "unavailable": {"missing_history": 1}}
    assert result["methods"]["candidate"]["brier_score"] == pytest.approx(0.025)
    assert result["methods"]["candidate"]["brier_skill_vs_reference"] == pytest.approx(0.9)
    assert result["methods"]["candidate"]["confusion"] == {"tp": 1, "fp": 0, "tn": 1, "fn": 0}
    empty = probability_metrics([], [], threshold=0.5)
    assert empty["brier_score"] is None and empty["true_skill_statistic"] is None
    assert probability_metrics([1, 0], [0.5, 0.5])["average_precision"] == 0.5
    assert probability_metrics([1, 0], [0.5, 0.5])["roc_auc"] == 0.5
    assert reliability([0, 1], [0.5, 1], [0, 0.5, 1])[1]["n"] == 2
    assert reliability([0, 1], [0.5, 1], [0, 0.5, 1])[0]["observed_rate"] is None
    with pytest.raises(ValueError):
        compare({"a": 0}, {"candidate": {"a": float("nan")}}, reference="candidate")


def test_paired_utc_blocks_reproducible_and_sparse_is_undefined():
    start = utc("2020-01-01T00:00:00Z")
    args = ([start + timedelta(days=2 * i) for i in range(4)], [0, 1, 0, 1],
            [0.1, 0.9, 0.1, 0.9], [0.5] * 4)
    kwargs = {"block_hours": 48, "draws": 100, "seed": 71}
    result = paired_brier_interval(*args, **kwargs)
    assert result == paired_brier_interval(*args, **kwargs)
    assert result["estimate"] == pytest.approx(-0.24) and result["block_count"] == 4
    assert paired_brier_interval(*(values[:1] for values in args), **kwargs) is None


def test_quiet_matching_uses_real_confirmation_and_one_warning_per_event():
    start = utc("2020-01-01T00:00:00Z")
    hour = timedelta(hours=1)
    onsets = [QuietOnset("a", start + 5 * hour), QuietOnset("a", start + 5 * hour),
              QuietOnset("b", start + 50 * hour)]
    warnings = [
        ConfirmedWarning("first", "q1", start, start + 3 * hour, start + 24 * hour),
        ConfirmedWarning("first", "q2", start + hour, start + 4 * hour, start + 25 * hour),
        ConfirmedWarning("next", "q2", start + hour, start + 4 * hour, start + 25 * hour),
        ConfirmedWarning("too-late", "q2", start + hour, start + 5 * hour, start + 25 * hour),
    ]
    report = quiet_episode_report(onsets, warnings, eligible_issue_ids={"q1", "q2"},
                                  verified_issue_ids={"q1", "q2"}, covered_quiet_days=2)
    assert report["detected_onsets"] == 1 and report["missed_onsets"] == 1
    assert report["warning_count"] == 3 and report["false_warning_count"] == 2
    assert report["median_lead_hours"] == 2
    missing = quiet_episode_report(onsets, warnings, eligible_issue_ids={"q1", "q2"},
                                   verified_issue_ids={"q1"}, covered_quiet_days=1)
    assert missing["unverifiable_warning_count"] == 2
    assert missing["false_warning_count"] == 0


def test_development_view_contract(splits):
    predictions = {"climatology": {row.issue_id: 0.5 for row in splits.roles["selection"]}}
    report = evaluate_development(splits, "selection", predictions, reference="climatology")
    view = development_view(splits, "selection", report, predictions, run_id="fixture-run",
                            reliability_method="climatology", edges=(0, 0.5, 1))
    assert view["claim_state"] == "development"
    assert view["verified_count"] == 4
    assert view["eligible_count"] == 5
    assert view["reliability_bins"][1]["observed_rate"] == 0.5
