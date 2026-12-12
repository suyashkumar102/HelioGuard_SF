from datetime import timedelta
from hashlib import sha256
import json
from math import log

import pytest

from helioguard.calibration.sigmoid import CalibrationScore, fit_sigmoid
from helioguard.evaluation.splits import utc
from helioguard.models import load_bundle, score_issue
from helioguard.models.baselines import fit_baselines, recent_strong_activity, score_baselines


def test_persistence_uses_known_revisions_and_does_not_use_future_inputs(science_fixture):
    cutoff = utc(science_fixture["issue_context"]["input_cutoff_utc"])
    ongoing = science_fixture["input_snapshot"]["events"][0]
    quiet = dict(ongoing, activity_state="settled")
    future = dict(ongoing, reported_class="M2.0", revision=1, available_at_utc="2020-01-01T12:30:00Z")
    snapshot = {"events": [future, quiet], "event_history_coverage": "verified"}
    assert recent_strong_activity(snapshot, cutoff) is False
    assert recent_strong_activity(snapshot, cutoff + timedelta(hours=1)) is True
    assert recent_strong_activity(dict(snapshot, events=[ongoing]), cutoff) is None
    assert recent_strong_activity(dict(snapshot, event_history_coverage="unknown"), cutoff) is None


def test_baselines_train_once_and_track_unavailable_history(splits):
    snapshots = {}
    for row in splits.roles["train"]:
        events = []
        if row.outcome:
            events.append({"event_id": row.issue_id, "catalog_id": "fixture",
                           "onset_at_utc": row.issued_at - timedelta(hours=1),
                           "available_at_utc": row.issued_at, "reported_class": "M2.0",
                           "activity_state": "settled", "revision": 0})
        snapshots[row.issue_id] = {"events": events, "event_history_coverage": "verified"}
    model = fit_baselines(splits, snapshots, smoothing=2)
    assert model.train_issues == 4 and model.bucket_counts == (2, 2)
    assert model.climatology == 0.5
    selection = splits.roles["selection"]
    assert model.predict(snapshots["train-0"], selection[0].input_cutoff)["persistence_24h"] == 0.25
    assert score_baselines(model, selection, {})["persistence_24h"] == dict.fromkeys(
        (row.issue_id for row in selection), None)
    with pytest.raises(ValueError, match="precedes"):
        model.predict(None, splits.blocks["train"].start)


def test_sigmoid_fit_is_independent_and_requires_both_classes(splits):
    cutoff = splits.blocks["train"].end
    scores = [CalibrationScore(row.issue_id, "fixture", cutoff, row.outcome * 2 - 1)
              for row in splits.roles["calibration"]]
    fit = fit_sigmoid(splits, scores, bundle_id="fixture", training_cutoff=cutoff)
    assert fit.predict(-1) < 0.5 < fit.predict(1)
    bad = [CalibrationScore("selection-0", "fixture", cutoff, 0)]
    with pytest.raises(ValueError, match="independent"):
        fit_sigmoid(splits, bad, bundle_id="fixture", training_cutoff=cutoff)
    with pytest.raises(ValueError, match="both classes"):
        fit_sigmoid(splits, scores[:1], bundle_id="fixture", training_cutoff=cutoff)


def _write_fixture_bundle(tmp_path, science_fixture):
    row = science_fixture["feature_example"]["row"]
    expected = science_fixture["scorer_signature"]["expected"]
    payload = {
        "kind": "linear_logit", "coefficients": [1], "intercept": -1.25,
        "impute": [5e-8], "centers": [5e-8], "scales": [1e-6], "groups": ["long_band_level"],
        "sigmoid": {"slope": 1, "intercept": log(1 / 3) + 1},
    }
    model_bytes = json.dumps(payload).encode()
    (tmp_path / "model.json").write_bytes(model_bytes)
    manifest = {
        "schema_version": "0", "target_id": science_fixture["issue_context"]["target_id"],
        "bundle_id": "fixture-bundle-01", "split_id": "fixture-split",
        "preprocessing_id": "fixture-prep", "feature_schema_id": row["feature_schema_id"],
        "quality_policy_id": row["quality_policy_id"], "training_data": {"fixture_only": True},
        "engine": "helioguard-json-v0", "dependencies": {"helioguard-json": "0"},
        "feature_names": list(row["values"]), "supported_quality_states": ["normal"],
        "training_cutoff_utc": "2019-12-01T00:00:00Z", "fit_complete_at_utc": "2019-12-21T00:00:00Z",
        "calibration_cutoff_utc": "2019-12-20T00:00:00Z",
        "calibration_id": "fixture-map", "calibration_status": "validated",
        "calibration_evidence_id": "fixture-transfer-evidence",
        "file_digests": {"model.json": sha256(model_bytes).hexdigest()},
        "scorer_signature": {"feature_row": row, "expected_probability": expected["probability"],
                             "absolute_tolerance": 1e-9,
                             "expected_raw_margin": expected["explanation"]["output_value"]},
    }
    path = tmp_path / "manifest.json"
    raw = json.dumps(manifest).encode()
    path.write_bytes(raw)
    return path, sha256(raw).hexdigest()


def test_bundle_roundtrip_matches_fixture_probability_and_margin(tmp_path, science_fixture):
    path, digest = _write_fixture_bundle(tmp_path, science_fixture)
    bundle = load_bundle(path, expected_sha256=digest)
    row = science_fixture["feature_example"]["row"]
    result = score_issue(row, bundle)
    expected = science_fixture["scorer_signature"]["expected"]
    assert result["probability"] == pytest.approx(expected["probability"])
    assert result["calibration_state"] == "validated"
    explanation = result["explanation"]
    assert explanation["output_value"] == pytest.approx(expected["explanation"]["output_value"])
    assert sum(group["value"] for group in explanation["contributions"]) == pytest.approx(0.25)
    missing = dict(row, values={"xrs_b_last_w_m2": None})
    assert score_issue(missing, bundle)["explanation"]["output_value"] == -1.25
    with pytest.raises(ValueError, match="schema mismatch"):
        score_issue(dict(row, feature_schema_id="different"), bundle)
    with pytest.raises(ValueError, match="Unsupported quality"):
        score_issue(dict(row, quality={"state": "unavailable"}), bundle)
    with pytest.raises(ValueError, match="later"):
        score_issue(dict(row, input_cutoff_utc="2019-12-15T00:00:00Z"), bundle)
    with pytest.raises(ValueError, match="Manifest digest"):
        load_bundle(path, expected_sha256="0" * 64)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["scorer_signature"]["expected_probability"] = 0.3
    invalid_signature = json.dumps(manifest).encode()
    path.write_bytes(invalid_signature)
    with pytest.raises(ValueError, match="probability signature"):
        load_bundle(path, expected_sha256=sha256(invalid_signature).hexdigest())
    path, digest = _write_fixture_bundle(tmp_path, science_fixture)
    (tmp_path / "model.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="payload digest"):
        load_bundle(path, expected_sha256=digest)
