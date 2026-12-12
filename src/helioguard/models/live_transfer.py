"""Bind an experimental SWPC deployment to a pinned parent and paired-source audit."""

from dataclasses import replace
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from helioguard.evaluation.splits import TARGET_ID, utc

from .bundle import VerifiedBundle, load_bundle


SWPC_GOES18 = ("noaa-swpc-goes-xrs-json", "GOES-18")
TRANSFER_VERSION = "goes18-swpc-transfer-v1"
SOURCE_XRS_FEATURES = (
    "median_6h", "floor_24h", "floor_72h", "peak_1h", "peak_6h", "peak_24h",
    "peak_72h", "m_episodes_24h", "m_episodes_72h",
)


def qualification_failures(report: dict) -> tuple[str, ...]:
    """Evaluate a transport comparison, separately from forecast skill or live authorization."""
    failures = []
    if report["paired_issues"] < 24 or report["paired_utc_days"] < 2:
        failures.append("insufficient_paired_windows")
    if report["paired_issues"] != report["archive_eligible_issues"]:
        failures.append("live_feature_unavailable_in_archive_eligible_window")
    if not report["paired_without_m_excursions"]:
        failures.append("quiet_window_feature_unchecked")
    if not all(isinstance(report[key], (float, int)) and isfinite(report[key]) and 0 <= report[key] <= limit
               for key, limit in (("p95_probability_delta", .02), ("max_probability_delta", .05))):
        failures.append("probability_transport_difference")
    if report["persistence_bin_disagreements"]:
        failures.append("persistence_regime_disagreement")
    if report["selected_feature_null_disagreements"]:
        failures.append("selected_feature_mask_disagreement")
    return tuple(failures)


def load_experimental_bundle(
    parent_path: Path, *, parent_sha256: str, evidence_path: Path, evidence_sha256: str,
) -> VerifiedBundle:
    """Create a separate experimental runtime identity while keeping the saved research bundle intact."""
    from helioguard.features.temporal import OPERATIONAL, SPEC

    raw = evidence_path.read_bytes()
    if sha256(raw).hexdigest() != evidence_sha256:
        raise ValueError("Compatibility evidence digest mismatch")
    evidence = json.loads(raw)
    parent = load_bundle(parent_path, expected_sha256=parent_sha256)
    if (evidence["schema_version"] != TRANSFER_VERSION or evidence["target_id"] != TARGET_ID
            or evidence["parent_manifest_sha256"] != parent_sha256 or evidence["parent_bundle_id"] != parent.bundle_id
            or tuple(evidence["archive_source"]) != OPERATIONAL or tuple(evidence["live_source"]) != SWPC_GOES18
            or parent.scope != "hindcast_only" or parent.source != OPERATIONAL or parent.calibrator is None
            or parent.feature_names != SOURCE_XRS_FEATURES or tuple(evidence["feature_names"]) != parent.feature_names
            or parent.feature_schema_id != SPEC.feature_schema_id or parent.quality_policy_id != SPEC.policy.quality_policy_id
            or evidence["feature_schema_id"] != parent.feature_schema_id
            or evidence["quality_policy_id"] != parent.quality_policy_id):
        raise ValueError("Compatibility evidence does not match the historical model and current input contract")
    first, last = (utc(evidence[field]) for field in ("comparison_start_utc", "comparison_end_utc"))
    captured, assessed = (utc(evidence[field]) for field in ("live_capture_received_at_utc", "assessed_at_utc"))
    if not first < last <= captured <= assessed or assessed < parent.fit_complete_at_utc:
        raise ValueError("Invalid transfer evidence chronology")
    if qualification_failures(evidence["metrics"]):
        raise ValueError("Transfer evidence did not meet the experimental compatibility criteria")
    rates = tuple(evidence["xrs_persistence"])
    if len(rates) != 2 or any(type(p) not in (float, int) or not isfinite(p) or not 0 <= p <= 1 for p in rates):
        raise ValueError("Invalid fitted XRS persistence rates")
    return replace(
        parent, scope="experimental_live", source=SWPC_GOES18,
        bundle_id=f"{parent.bundle_id}-swpc-{evidence_sha256[:12]}",
        compatibility_sha256=evidence_sha256, compatible_from_utc=assessed, xrs_persistence=rates,
        experimental_quiet_only=True,
    )
