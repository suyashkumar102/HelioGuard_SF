"""Pure causal features computed from observations and events visible at issue time."""

from datetime import timedelta
from math import log10
from statistics import linear_regression, median
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from helioguard.data.events import AsOfEvent, quiet_at_cutoff
from helioguard.data.records import IssueContext, UtcTime
from helioguard.data.snapshots import InputSnapshot
from helioguard.data.xrs import MINUTE

from .quality import FeatureQuality, QualityPolicy, Source, Window, assess_quality, source_segment, window_at


Statistic = Literal[
    "last_w_m2", "last_log10", "age_minutes", "median_log10", "p10_log10", "max_log10", "spread_log10",
    "slope_dex_per_minute", "background_contrast_log10", "coverage_b", "gap_b_minutes", "paired_log10_ratio", "recent_m1",
    "temporal_v1",
]
UNWINDOWED = {"last_w_m2", "last_log10", "age_minutes", "recent_m1"}
TELEMETRY = {"coverage_b", "gap_b_minutes", "age_minutes", "recent_m1"}


class FeatureDefinition(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    statistic: Statistic
    window_minutes: int | None = Field(default=None, gt=0)
    background_minutes: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_windows(self) -> "FeatureDefinition":
        if (self.window_minutes is None) != (self.statistic in UNWINDOWED):
            raise ValueError("Window length is required for windowed statistics only")
        if self.statistic == "background_contrast_log10":
            if self.background_minutes is None or self.background_minutes <= self.window_minutes:
                raise ValueError("Background contrast requires a longer background window")
        elif self.background_minutes is not None:
            raise ValueError("Only background contrast accepts a second window")
        return self


class FeatureSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: Literal["0"] = "0"
    feature_schema_id: str = Field(min_length=1)
    policy: QualityPolicy
    quiet_lookback_hours: int = Field(gt=0)
    window_delay_minutes: int = Field(default=0, ge=0)
    features: tuple[FeatureDefinition, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_feature_names(self) -> "FeatureSpec":
        if len(set(self.feature_names)) != len(self.features):
            raise ValueError("Feature names must be unique and ordered")
        return self

    @property
    def feature_names(self) -> tuple[str, ...]:
        return tuple(feature.name for feature in self.features)


class FeatureRow(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)

    issue_id: str
    snapshot_id: str
    input_cutoff_utc: UtcTime
    feature_schema_id: str
    quality_policy_id: str
    values: dict[str, float | None]
    quality: FeatureQuality
    quiet_at_issue: bool | None


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = fraction * (len(ordered) - 1)
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (index - lower) * (ordered[upper] - ordered[lower])


def _statistic(
    definition: FeatureDefinition, windows: dict[int, Window], quality: FeatureQuality,
    source: Source | None, policy: QualityPolicy, quiet: bool | None,
) -> float | None:
    kind = definition.statistic
    if kind == "recent_m1":
        return None if quiet is None else float(not quiet)
    if kind == "age_minutes":
        return quality.latest_age_minutes
    window = windows.get(definition.window_minutes or policy.quality_window_minutes)
    if window is None:
        return None
    if kind == "coverage_b":
        return window.fraction("xrs_b")
    if kind == "gap_b_minutes":
        return float(window.coverage["xrs_b"].longest_unflagged_positive_gap_minutes)
    if quality.state == "unavailable" or not window.supports("xrs_b", policy):
        return None
    samples = window.signals["xrs_b"]
    logs = [log10(row.flux_w_m2) for row in samples]
    if kind == "last_w_m2":
        return samples[-1].flux_w_m2
    if kind == "last_log10":
        return logs[-1]
    if kind == "median_log10":
        return median(logs)
    if kind == "p10_log10":
        return _percentile(logs, .10)
    if kind == "max_log10":
        return max(logs)
    if kind == "spread_log10":
        return _percentile(logs, .90) - _percentile(logs, .10)
    if kind == "background_contrast_log10":
        background = windows[definition.background_minutes]
        if background.supports("xrs_b", policy):
            return median(logs) - _percentile([log10(row.flux_w_m2) for row in background.signals["xrs_b"]], .10)
        return None
    if kind == "slope_dex_per_minute":
        elapsed = [(row.sample_at_utc - samples[0].sample_at_utc) / MINUTE for row in samples]
        required_span = max(1, (window.minutes - 1) * policy.minimum_coverage)
        return linear_regression(elapsed, logs).slope if elapsed[-1] >= required_span else None
    if kind == "paired_log10_ratio" and source in policy.paired_sources and window.supports("xrs_a", policy):
        short_band = {row.sample_at_utc: log10(row.flux_w_m2) for row in window.signals["xrs_a"]}
        ratios = [short_band[row.sample_at_utc] - value for row, value in zip(samples, logs, strict=True)
                  if row.sample_at_utc in short_band]
        if len(ratios) / window.minutes >= policy.minimum_coverage:
            return median(ratios)
    return None


def build_issue_features(snapshot: InputSnapshot, issue_context: IssueContext, feature_spec: FeatureSpec) -> FeatureRow:
    if any(item.statistic == "temporal_v1" for item in feature_spec.features):
        from .temporal import snapshot_features

        return snapshot_features(snapshot, issue_context, feature_spec)
    cutoff = issue_context.input_cutoff_utc
    policy = feature_spec.policy
    lookback = timedelta(hours=feature_spec.quiet_lookback_hours)
    history = snapshot.event_history_view(start=cutoff - lookback, cutoff=cutoff)
    quiet = quiet_at_cutoff((AsOfEvent.model_validate(row) for row in history["events"]), cutoff,
                            lookback=lookback, coverage_verified=history["event_history_coverage"] == "verified")

    end = cutoff.replace(second=0, microsecond=0) - feature_spec.window_delay_minutes * MINUTE
    durations = {policy.quality_window_minutes}
    for feature in feature_spec.features:
        durations.update(length for length in (feature.window_minutes, feature.background_minutes) if length is not None)
    start = end - max(durations) * MINUTE
    rows = tuple(row for row in snapshot.eligible_observations(cutoff) if start < row.bucket_end_utc <= end)
    source, segment, error, changed = source_segment(rows)
    windows = {length: window_at(segment, end, length) for length in sorted(durations)} if source in policy.approved_sources else {}
    quality = assess_quality(source, windows.get(policy.quality_window_minutes), cutoff, policy,
                             source_error=error, source_changed=changed)
    values = {feature.name: _statistic(feature, windows, quality, source, policy, quiet) for feature in feature_spec.features}
    if quality.state == "normal" and any(values[feature.name] is None for feature in feature_spec.features
                                         if feature.statistic not in TELEMETRY):
        quality = quality.model_copy(update={"state": "degraded", "reasons": quality.reasons + ("feature_window_incomplete",)})
    return FeatureRow(issue_id=issue_context.issue_id, snapshot_id=snapshot.snapshot_id, input_cutoff_utc=cutoff,
                      feature_schema_id=feature_spec.feature_schema_id, quality_policy_id=policy.quality_policy_id,
                      values=values, quality=quality, quiet_at_issue=quiet)
