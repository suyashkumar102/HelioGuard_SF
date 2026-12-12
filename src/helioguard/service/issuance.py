"""Build and persist one research forecast attempt from an immutable snapshot."""

from datetime import timedelta
from hashlib import sha256
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from helioguard.data.labels import HORIZON
from helioguard.data.records import IssueContext, UtcTime
from helioguard.data.snapshots import InputSnapshot
from helioguard.features import FeatureRow, FeatureSpec, build_issue_features
from helioguard.models.bundle import VerifiedBundle, score_issue

from .read import iso_utc, parse_utc
from .storage import Ledger


HOUR = timedelta(hours=1)
ALERT_LEVELS = ("high", "critical")


class RiskPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False, extra="forbid")

    policy_id: str = Field(min_length=1)
    bundle_id: str = Field(min_length=1)
    validation_id: str = Field(min_length=1)
    frozen_at_utc: UtcTime
    moderate: Annotated[float, Field(gt=0, lt=1)]
    high: Annotated[float, Field(gt=0, lt=1)]
    critical: Annotated[float, Field(gt=0, le=1)]
    confirmation_issues: int = Field(ge=1, le=24)
    cooldown_hours: float = Field(ge=0, le=72)

    @model_validator(mode="after")
    def ordered_thresholds(self) -> "RiskPolicy":
        if not self.moderate < self.high < self.critical:
            raise ValueError("Risk thresholds must increase")
        return self

    def level(self, probability: float) -> str:
        if probability >= self.critical:
            return "critical"
        if probability >= self.high:
            return "high"
        return "moderate" if probability >= self.moderate else "low"


def _advisory_for(ledger: Ledger, forecast: dict, policy: RiskPolicy) -> dict | None:
    level = forecast["risk_level"]
    if level not in ALERT_LEVELS:
        return None
    nominal = parse_utc(forecast["nominal_issue_at_utc"])
    first = nominal
    consecutive = 1
    while previous := ledger.issue_for_slot(forecast["mode"], forecast["run_id"], iso_utc(first - HOUR),
                                            forecast["target_id"]):
        if previous["policy_id"] != policy.policy_id or previous["risk_level"] not in ALERT_LEVELS:
            break
        if parse_utc(previous["issued_at_utc"]) > parse_utc(forecast["issued_at_utc"]):
            break
        first -= HOUR
        consecutive += 1
    if consecutive < policy.confirmation_issues:
        return None

    identity = f"{forecast['run_id']}|{policy.policy_id}|{iso_utc(first)}"
    episode_id = f"episode_{sha256(identity.encode()).hexdigest()[:24]}"
    triggered = parse_utc(forecast["issued_at_utc"])
    latest, episode = ledger.latest_advisories(forecast["run_id"], policy.policy_id, triggered, episode_id)
    if episode and (episode["risk_level"] == "critical" or level == "high"):
        return None
    cooldown = bool(latest and latest["episode_id"] != episode_id
                    and triggered - parse_utc(latest["triggered_at_utc"]) < timedelta(hours=policy.cooldown_hours))
    return {
        "advisory_id": f"{episode_id}_{level}", "episode_id": episode_id, "policy_id": policy.policy_id,
        "triggered_at_utc": iso_utc(triggered), "state": "suppressed" if cooldown else "recorded",
        "reason": "cooldown" if cooldown else f"{level}_level",
    }


def issue_snapshot(ledger: Ledger, *, issue: IssueContext, run_id: str, mode: str, snapshot: InputSnapshot,
                   spec: FeatureSpec, bundle: VerifiedBundle | None, policy: RiskPolicy | None = None,
                   artifact_error: str = "missing_artifact") -> dict:
    """Use the same pure feature and scorer functions for live and hindcast runs."""
    nominal = iso_utc(issue.nominal_issue_at_utc)
    original = ledger.issue_for_slot(mode, run_id, nominal, issue.target_id)
    if original is not None:
        return original
    feature = build_issue_features(snapshot, issue, spec)
    return issue_from_features(ledger, issue=issue, run_id=run_id, mode=mode, feature=feature, spec=spec,
                               bundle=bundle, policy=policy, artifact_error=artifact_error, snapshot=snapshot)


def issue_from_features(ledger: Ledger, *, issue: IssueContext, run_id: str, mode: str, feature: FeatureRow,
                        spec: FeatureSpec, bundle: VerifiedBundle | None, policy: RiskPolicy | None = None,
                        artifact_error: str = "missing_artifact", snapshot: InputSnapshot | None = None) -> dict:
    """Persist a validated batch row or the equivalent single-snapshot calculation."""
    if (feature.issue_id != issue.issue_id or feature.input_cutoff_utc != issue.input_cutoff_utc
            or (snapshot is not None and feature.snapshot_id != snapshot.snapshot_id)
            or (mode != "hindcast" and snapshot is None)):
        raise ValueError("Inconsistent issue, feature or snapshot identity")
    quality = feature.quality
    reason = None
    score = None
    bundle_id = None
    if quality.state == "unavailable":
        if "stale_observations" in quality.reasons:
            reason = "stale_observations"
        elif quality.source is not None and quality.source not in spec.policy.approved_sources:
            reason = "unsupported_source"
        elif snapshot is not None and {"no_visible_samples", "no_usable_xrs_b"}.intersection(quality.reasons) and any(
                 row.band == "xrs_b" and not row.quality_flags and (row.flux_w_m2 or 0) > 0
                 and row.bucket_end_utc <= issue.input_cutoff_utc - timedelta(minutes=spec.policy.maximum_age_minutes)
                 and row.available_at_utc <= issue.input_cutoff_utc for row in snapshot.observations):
            reason = "stale_observations"
        else:
            reason = "insufficient_coverage"
    elif bundle is None:
        reason = artifact_error
    elif bundle.scope == "hindcast_only" and mode != "hindcast":
        reason = "research_only_artifact"
    elif bundle.scope == "experimental_live" and (
        mode != "live" or not bundle.compatibility_sha256 or bundle.compatible_from_utc is None
        or bundle.compatible_from_utc > issue.input_cutoff_utc or snapshot is None
        or snapshot.availability_basis != "observed"
    ):
        reason = "compatibility_evidence_unavailable"
    elif bundle.source is not None and bundle.source != quality.source:
        reason = "unsupported_source"
    elif (mode == "live" and bundle.fit_complete_at_utc > issue.issued_at_utc) or (
        mode == "hindcast" and bundle.information_cutoff >= issue.input_cutoff_utc
    ):
        reason = "bundle_vintage"
    elif quality.state not in bundle.supported_quality_states:
        reason = "unsupported_quality"
    elif bundle.scope == "experimental_live" and any(feature.values.get(name) is None for name in bundle.feature_names):
        reason = "missing_model_inputs"
    elif bundle.scope == "experimental_live" and bundle.experimental_quiet_only and (
        feature.values.get("m_episodes_24h") != 0 or feature.values.get("m_episodes_72h") != 0
    ):
        reason = "unverified_excursion_regime"
    else:
        try:
            projected = feature.model_dump(mode="json")
            if tuple(name for name in spec.feature_names if name in bundle.feature_names) != bundle.feature_names:
                raise ValueError("Bundle feature order differs from the feature specification")
            projected["values"] = {name: feature.values[name] for name in bundle.feature_names}
            score = score_issue(projected, bundle)
            bundle_id = bundle.bundle_id
        except (ArithmeticError, ValueError):
            reason = "schema_mismatch"

    if score is None:
        score = dict(probability=None, baseline=None, calibration_state=None, explanation=None)
        availability = "unavailable"
    else:
        availability = "degraded" if quality.state == "degraded" else "available"
        if availability == "degraded":
            reason = quality.reasons[0] if quality.reasons else "partial_coverage"
    active_policy = policy if (
        policy is not None and bundle is not None and bundle.scope != "experimental_live"
        and policy.bundle_id == bundle_id and policy.frozen_at_utc <= issue.input_cutoff_utc
        and score["calibration_state"] == "validated" and quality.state == "normal"
    ) else None
    record = {
        **issue.model_dump(mode="json"), "run_id": run_id, "mode": mode,
        "horizon_end_utc": iso_utc(issue.issued_at_utc + HORIZON), "snapshot_id": feature.snapshot_id,
        "bundle_id": bundle_id, "policy_id": active_policy.policy_id if active_policy else None,
        "availability": availability, "reason": reason, "quality": quality.model_dump(mode="json"), **score,
        "risk_level": active_policy.level(score["probability"]) if active_policy else None,
    }
    if bundle is not None and bundle.scope == "experimental_live":
        record["experimental_compatibility_sha256"] = bundle.compatibility_sha256
    return ledger.issue(record, advisory_factory=(
        (lambda saved: _advisory_for(ledger, saved, active_policy)) if active_policy is not None else None
    ))
