"""Data-only bundle loading and pure v0 issue scoring."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import isclose, isfinite
import json
from pathlib import Path

from helioguard.calibration.sigmoid import SigmoidMap, sigmoid
from helioguard.evaluation.metrics import probability
from helioguard.evaluation.splits import TARGET_ID, utc
from helioguard.explainability.linear import linear_explanation


def _number(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError("Bundle and feature values must be finite")
    return float(value)


@dataclass(frozen=True)
class VerifiedBundle:
    bundle_id: str
    feature_schema_id: str
    quality_policy_id: str
    feature_names: tuple[str, ...]
    information_cutoff: datetime
    fit_complete_at_utc: datetime
    supported_quality_states: frozenset[str]
    constant: float | None
    coefficients: tuple[float, ...]
    impute: tuple[float, ...]
    centers: tuple[float, ...]
    scales: tuple[float, ...]
    groups: tuple[str, ...]
    intercept: float
    calibrator: SigmoidMap | None
    scope: str = "standard"
    source: tuple[str, str] | None = None
    training_ranges: tuple[tuple[float, float], ...] = ()
    climatology: float | None = None
    compatibility_sha256: str | None = None
    compatible_from_utc: datetime | None = None
    xrs_persistence: tuple[float, float] | None = None
    experimental_quiet_only: bool = False


def load_bundle(manifest_path: str | Path, *, expected_sha256: str) -> VerifiedBundle:
    """Verify an operator-pinned manifest, payload digest and score signature.

    The caller supplies the approved digest from its trusted configuration.
    JSON payloads contain numbers and metadata. The loader never executes them.
    """
    path = Path(manifest_path)
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("Manifest digest mismatch")
    manifest = json.loads(raw)
    if manifest["schema_version"] != "0" or manifest["target_id"] != TARGET_ID:
        raise ValueError("Unsupported bundle schema or target")
    if any(not manifest[key] for key in (
        "bundle_id", "split_id", "preprocessing_id", "feature_schema_id", "quality_policy_id",
        "training_data", "dependencies",
    )):
        raise ValueError("Incomplete bundle lineage")
    if manifest["engine"] != "helioguard-json-v0":
        raise ValueError("Unsupported model engine")
    fitting = utc(manifest["training_cutoff_utc"])
    completed = utc(manifest["fit_complete_at_utc"])
    calibration = (utc(manifest["calibration_cutoff_utc"])
                   if manifest["calibration_cutoff_utc"] is not None else None)
    if completed < fitting or (calibration is not None and not fitting < calibration <= completed):
        raise ValueError("Incompatible fitting or calibration chronology")
    information_cutoff = calibration or fitting
    scope = manifest.get("scope", "standard")
    if scope not in ("standard", "hindcast_only"):
        raise ValueError("Unsupported artifact scope")
    if scope == "hindcast_only":
        decision = utc(manifest["decision_cutoff_utc"])
        if not information_cutoff < decision <= completed:
            raise ValueError("Invalid artifact decision cutoff")
        information_cutoff = decision
    if not isinstance(manifest["feature_names"], list):
        raise ValueError("Feature names must be an ordered array")
    names = tuple(manifest["feature_names"])
    states = frozenset(manifest["supported_quality_states"])
    if (any(not isinstance(name, str) or not name for name in names) or len(set(names)) != len(names)
            or not states or states - {"normal", "degraded"}):
        raise ValueError("Invalid feature order or supported quality states")
    model_bytes = path.with_name("model.json").read_bytes()
    if sha256(model_bytes).hexdigest() != manifest["file_digests"]["model.json"]:
        raise ValueError("Model payload digest mismatch")
    model = json.loads(model_bytes)
    kind = model["kind"]
    constant = None
    coefficients = impute = centers = scales = groups = ()
    intercept = 0.0
    if kind == "constant":
        constant = probability(model["probability"])
        if names:
            raise ValueError("A constant bundle cannot declare model features")
    elif kind == "linear_logit":
        coefficients, impute, centers, scales = (
            tuple(map(_number, model[field])) for field in ("coefficients", "impute", "centers", "scales")
        )
        groups = tuple(model["groups"])
        intercept = _number(model["intercept"])
        if (not names or any(len(values) != len(names) for values in
                             (coefficients, impute, centers, scales, groups))
                or any(s <= 0 for s in scales)
                or any(not isinstance(group, str) or not group for group in groups)):
            raise ValueError("Incompatible linear-model feature vectors")
    else:
        raise ValueError("Unsupported portable model kind")
    mapping = model.get("sigmoid")
    calibrator = None
    if mapping is not None:
        if (kind != "linear_logit" or calibration is None or not manifest["calibration_id"]
                or not manifest.get("calibration_evidence_id")
                or manifest["calibration_status"] != "validated"):
            raise ValueError("Calibrator requires explicitly approved independent evidence")
        calibrator = SigmoidMap(_number(mapping["slope"]), _number(mapping["intercept"]))
        if calibrator.slope < 0:
            raise ValueError("Calibration slope must be monotone")
    elif calibration is not None or manifest["calibration_id"] is not None or manifest["calibration_status"] != "identity":
        raise ValueError("Identity bundles cannot declare a fitted calibrator")
    source = None
    ranges = ()
    climate = None
    if scope == "hindcast_only":
        source = tuple(manifest["source"])
        ranges = tuple((_number(lo), _number(hi)) for lo, hi in model["training_ranges"])
        climate = probability(model["training_climatology"])
        if (len(source) != 2 or any(not isinstance(item, str) or not item for item in source)
                or len(ranges) != len(names) or any(lo > hi for lo, hi in ranges)):
            raise ValueError("Inconsistent research applicability metadata")
    bundle = VerifiedBundle(manifest["bundle_id"], manifest["feature_schema_id"],
                            manifest["quality_policy_id"], names, information_cutoff, completed, states,
                            constant, coefficients, impute, centers, scales, groups, intercept, calibrator,
                            scope, source, ranges, climate)
    signature = manifest["scorer_signature"]
    actual = score_issue(signature["feature_row"], bundle)
    tolerance = _number(signature["absolute_tolerance"])
    if not 0 < tolerance <= 1e-6 or not isclose(
        actual["probability"], probability(signature["expected_probability"]), abs_tol=tolerance, rel_tol=0,
    ):
        raise ValueError("Scorer probability signature mismatch")
    expected_margin = signature["expected_raw_margin"]
    actual_margin = actual["explanation"]["output_value"] if actual["explanation"] else None
    if ((expected_margin is None) != (actual_margin is None) or
            (actual_margin is not None and not isclose(actual_margin, _number(expected_margin),
                                                      abs_tol=tolerance, rel_tol=0))):
        raise ValueError("Scorer margin signature mismatch")
    return bundle


def standardized_inputs(values, bundle: VerifiedBundle) -> list[float]:
    return [
        ((impute if values[name] is None else _number(values[name])) - center) / scale
        for name, impute, center, scale in zip(bundle.feature_names, bundle.impute,
                                               bundle.centers, bundle.scales, strict=True)
    ]


def score_issue(feature_row, verified_bundle: VerifiedBundle) -> dict:
    """Score one FeatureRow with immutable transforms and no fitting or external reads."""
    bundle = verified_bundle
    if (feature_row["feature_schema_id"] != bundle.feature_schema_id
            or feature_row["quality_policy_id"] != bundle.quality_policy_id):
        raise ValueError("Feature or quality schema mismatch")
    if feature_row["quality"]["state"] not in bundle.supported_quality_states:
        raise ValueError("Unsupported quality state")
    if bundle.source and tuple(feature_row["quality"].get("source") or ()) != bundle.source:
        raise ValueError("Unsupported observation source for this bundle")
    if utc(feature_row["input_cutoff_utc"]) < bundle.information_cutoff:
        raise ValueError("Bundle used information later than the feature cutoff")
    values = feature_row["values"]
    if set(values) != set(bundle.feature_names):
        raise ValueError("Feature names differ from frozen bundle")
    explanation = None
    if bundle.constant is not None:
        estimate = bundle.constant
    else:
        transformed = standardized_inputs(values, bundle)
        explanation = linear_explanation(bundle.intercept, bundle.coefficients, transformed, bundle.groups)
        margin = _number(explanation["output_value"])
        estimate = bundle.calibrator.predict(margin) if bundle.calibrator else sigmoid(margin)
    result = {
        "probability": probability(estimate),
        "calibration_state": "validated" if bundle.calibrator else "identity",
        "baseline": None,
        "explanation": explanation,
    }
    if bundle.climatology is not None:
        result["baseline"] = {"method": "training_climatology", "probability": bundle.climatology}
    if bundle.xrs_persistence is not None and values.get("peak_24h") is not None:
        result["baseline"] = {"method": "xrs_persistence",
                              "probability": bundle.xrs_persistence[int(_number(values["peak_24h"]) >= -5)]}
    if bundle.training_ranges:
        result["applicability"] = {
            "scope": bundle.scope,
            "imputed_features": [name for name in bundle.feature_names if values[name] is None],
            "outside_training_p01_p99": [
                name for name, (lo, hi) in zip(bundle.feature_names, bundle.training_ranges, strict=True)
                if values[name] is not None and not lo <= values[name] <= hi
            ],
        }
    return result
