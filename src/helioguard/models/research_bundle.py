"""Export portable, explicitly retrospective logistic artifacts and verify all audit scores."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from math import isclose
from pathlib import Path

import numpy as np

from helioguard.calibration.sigmoid import sigmoid
from helioguard.data.acquire import _write
from helioguard.data.archive_development import _json
from helioguard.data.records import TARGET_ID
from helioguard.evaluation.splits import utc_text
from helioguard.features.temporal import COLUMNS, OPERATIONAL, SPEC

from .bundle import load_bundle, score_issue
from .experiment import feature_matrix, outcomes

ARTIFACT_ROOT = Path("artifacts/phase3")


def portable_model(model, train, method, mapping):
    if not hasattr(model.estimator, "coef_") or method not in ("identity", "sigmoid"):
        raise ValueError("The research artifact requires a supported linear model and mapping")
    bounds = np.nanquantile(feature_matrix(train, model.names), [.01, .99], axis=0).T
    payload = {
        "kind": "linear_logit", "coefficients": model.estimator.coef_[0].tolist(),
        "intercept": float(model.estimator.intercept_[0]), "centers": model.centers.tolist(),
        "scales": model.scales.tolist(), "impute": model.medians.tolist(),
        "groups": [COLUMNS[name][0] for name in model.names], "training_ranges": bounds.tolist(),
        "training_climatology": float(np.mean(outcomes(train))),
    }
    if method == "sigmoid":
        payload["sigmoid"] = mapping
    return payload


def export_bundle(study, results, model, *, root=ARTIFACT_ROOT):
    decision = results["decision"]
    run_id = results["run_id"]
    directory = root / run_id
    train = study.rows("train") + study.rows("selection")
    payload = portable_model(model, train, decision["calibration"], decision["mapping"])
    raw = _json(payload)
    if sha256(raw).hexdigest() != decision["model_sha256"]:
        raise ValueError("Fitted parameters changed after the decision was frozen")
    # Loader self-test only. The reference vector consists of the fitting medians.
    signature = {
        "feature_schema_id": SPEC.feature_schema_id, "quality_policy_id": SPEC.policy.quality_policy_id,
        "input_cutoff_utc": decision["decision_cutoff_utc"], "quality": {"state": "normal", "source": list(OPERATIONAL)},
        "values": dict(zip(model.names, model.medians.tolist(), strict=True)),
    }
    margin = float(model.estimator.decision_function(((model.medians - model.centers) / model.scales)[None, :])[0])
    mapping = decision["mapping"]
    expected = sigmoid(mapping["slope"] * margin + mapping["intercept"]) if mapping else sigmoid(margin)
    calibrated = decision["calibration"] == "sigmoid"
    manifest = {
        "schema_version": "0", "engine": "helioguard-json-v0", "target_id": TARGET_ID,
        "bundle_id": f"{run_id}-{model.name}", "scope": "hindcast_only", "source": list(OPERATIONAL),
        "feature_schema_id": SPEC.feature_schema_id, "quality_policy_id": SPEC.policy.quality_policy_id,
        "feature_names": list(model.names), "split_id": study.split.split_id,
        "training_data": {"data_digest": study.dataset["issues_sha256"], "roles": ["train", "selection"],
                          "labels": study.dataset["inputs"]["label_version"]},
        "training_cutoff_utc": utc_text(study.split.blocks["calibration"].start - timedelta(seconds=1)),
        "decision_cutoff_utc": decision["decision_cutoff_utc"],
        "preprocessing_id": "train-median-standardize-v1",
        "calibration_cutoff_utc": (utc_text(study.split.blocks["calibration"].end - timedelta(seconds=1))
                                   if calibrated else None),
        "calibration_id": f"{run_id}-sigmoid" if calibrated else None,
        "calibration_status": "validated" if calibrated else "identity",
        "calibration_evidence_id": sha256(_json(results["mapping_transfer"])).hexdigest() if calibrated else None,
        "supported_quality_states": ["normal", "degraded"], "dependencies": results["dependencies"],
        "file_digests": {"model.json": decision["model_sha256"]},
        "scorer_signature": {"kind": "training_median_self_test", "feature_row": signature,
                             "expected_probability": expected, "expected_raw_margin": margin, "absolute_tolerance": 1e-9},
    }
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "manifest.json"
    if path.exists():
        previous = json.loads(path.read_bytes())
        manifest["fit_complete_at_utc"] = previous["fit_complete_at_utc"]
        if previous != manifest or (directory / "model.json").read_bytes() != raw:
            raise ValueError("Existing immutable research artifact has different contents")
    else:
        manifest["fit_complete_at_utc"] = utc_text(datetime.now(UTC))
        _write(directory / "model.json", raw)
        _write(path, _json(manifest))
    digest = sha256(_json(manifest)).hexdigest()
    bundle = load_bundle(path, expected_sha256=digest)
    return path, digest, bundle


def check_parity(study, bundle, predictions):
    count = 0
    worst = 0.0
    for key, expected in predictions.items():
        feature = study.issues[key]["feature"]
        row = dict(feature, values={name: feature["values"][name] for name in bundle.feature_names})
        score = score_issue(row, bundle)
        if not isclose(expected, score["probability"], rel_tol=0., abs_tol=1e-10):
            raise ValueError(f"Bundle and batch score differ at {key}")
        worst = max(worst, abs(score["probability"] - expected))
        count += 1
    return {"issued_count": count, "maximum_absolute_error": worst}
