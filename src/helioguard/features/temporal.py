"""GOES-18 research features shared by archived minute arrays and the snapshot scorer."""

from datetime import timedelta
import numpy as np

from helioguard.data.records import IssueContext
from helioguard.data.snapshots import InputSnapshot
from helioguard.data.xrs import LIVE_PRODUCT, MINUTE
from .build import FeatureDefinition, FeatureRow, FeatureSpec
from .quality import FeatureQuality, QualityPolicy, source_segment

OPERATIONAL = ("noaa-ncei-goes-r-xrsf-l2-avg1m-operational", "GOES-18")
LIVE = (LIVE_PRODUCT, "GOES-18")
LOOKBACK = 4320
DELAY = 4
COLUMNS = {
    # name: (temporal family, trailing minutes, units)
    "last_b": ("recent level", 15, "log10 W/m2"),
    "median_15m": ("recent level", 15, "log10 W/m2"),
    "median_1h": ("recent level", 60, "log10 W/m2"),
    "slope_15m": ("growth", 15, "dex/min"),
    "slope_1h": ("growth", 60, "dex/min"),
    "range_1h": ("variability", 60, "dex"),
    "range_6h": ("variability", 360, "dex"),
    "median_6h": ("background", 360, "log10 W/m2"),
    "floor_24h": ("background", 1440, "log10 W/m2"),
    "floor_72h": ("background", 4320, "log10 W/m2"),
    "peak_1h": ("recent activity", 60, "log10 W/m2"),
    "peak_6h": ("recent activity", 360, "log10 W/m2"),
    "peak_24h": ("recent activity", 1440, "log10 W/m2"),
    "peak_72h": ("recent activity", 4320, "log10 W/m2"),
    "m_episodes_24h": ("recent activity", 1440, "count"),
    "m_episodes_72h": ("recent activity", 4320, "count"),
    "contrast_1h_24h": ("growth", 1440, "dex"),
    "a_b_log_ratio_1h": ("channel ratio", 60, "dex"),
    "weak_episodes_24h": ("transition", 1440, "count"),
    "weak_episodes_6h": ("transition", 360, "count"),
    "floor_change": ("transition", 4320, "dex"),
    "ewma_change": ("transition", 360, "dex"),
    "upward_cusum": ("transition", 1440, "dex"),
}
SPEC = FeatureSpec(
    feature_schema_id="goes18-causal-minute-v1", quiet_lookback_hours=72, window_delay_minutes=DELAY,
    policy=QualityPolicy(
        quality_policy_id="goes18-lag4-coverage-v1", approved_sources=(OPERATIONAL, LIVE),
        paired_sources=(OPERATIONAL, LIVE), quality_window_minutes=15, minimum_coverage=.6,
        normal_coverage=.8, normal_gap_minutes=5, maximum_age_minutes=8, window_gap_fraction=.1,
    ),
    features=tuple(FeatureDefinition(name=name, statistic="temporal_v1", window_minutes=minutes, unit=unit)
                   for name, (_, minutes, unit) in COLUMNS.items()),
)


def _slope(values):
    indices = np.flatnonzero(np.isfinite(values))
    if len(indices) < 2 or indices[-1] - indices[0] < .6 * (len(values) - 1):
        return None
    centered = indices - indices.mean()
    return float((centered @ values[indices]) / (centered @ centered))


def _episodes(signal, threshold):
    """Group above-threshold excursions less than 30 minutes apart."""
    crossed = np.flatnonzero(signal >= threshold)
    if not len(crossed):
        return 0, 0
    boundaries = np.r_[0, np.flatnonzero(np.diff(crossed) >= 30) + 1]
    maxima = np.maximum.reduceat(signal[crossed], boundaries)
    return int(np.count_nonzero(maxima < 1e-5)), int(np.count_nonzero(maxima >= 1e-5))


def _values(a, b):
    log_b = np.log10(b)
    short = log_b[-60:]
    paired = np.isfinite(a[-60:]) & np.isfinite(short)
    ratio = np.log10(a[-60:][paired]) - short[paired]
    weak_6h, _ = _episodes(b[-360:], 2e-6)
    weak_24h, _ = _episodes(b[-1440:], 2e-6)
    _, strong_24h = _episodes(b[-1440:], 1e-5)
    _, strong_72h = _episodes(b, 1e-5)
    recent = np.nanmedian(short)
    floor24 = np.nanpercentile(log_b[-1440:], 10)
    floor72 = np.nanpercentile(log_b, 10)
    weights = np.exp2(np.arange(-359, 1) / 30)
    visible = np.isfinite(log_b[-360:])
    ewma = np.average(log_b[-360:][visible], weights=weights[visible])
    # Positive drift against the preceding 18 hours. Missing blocks reset accumulation.
    prior = np.nanmedian(log_b[-1440:-360])
    blocks = log_b[-360:].reshape(24, 15)
    good = np.isfinite(blocks).sum(axis=1) >= 9
    medians = np.zeros(len(blocks))
    medians[good] = np.nanmedian(blocks[good], axis=1)
    cusum = 0.0
    for level, valid in zip(medians, good):
        cusum = max(0., cusum + level - prior - .10) if valid else 0.
    values = {
        "last_b": log_b[np.flatnonzero(np.isfinite(log_b))[-1]],
        "median_15m": np.nanmedian(log_b[-15:]), "median_1h": recent,
        "slope_15m": _slope(log_b[-15:]), "slope_1h": _slope(short),
        "range_1h": np.diff(np.nanpercentile(short, [10, 90]))[0],
        "range_6h": np.diff(np.nanpercentile(log_b[-360:], [10, 90]))[0],
        "median_6h": np.nanmedian(log_b[-360:]), "floor_24h": floor24, "floor_72h": floor72,
        "peak_1h": np.nanmax(short), "peak_6h": np.nanmax(log_b[-360:]),
        "peak_24h": np.nanmax(log_b[-1440:]), "peak_72h": np.nanmax(log_b),
        "m_episodes_24h": strong_24h, "m_episodes_72h": strong_72h,
        "contrast_1h_24h": recent - floor24,
        "a_b_log_ratio_1h": np.median(ratio) if len(ratio) >= 36 else None,
        "weak_episodes_24h": weak_24h, "weak_episodes_6h": weak_6h,
        "floor_change": floor24 - floor72, "ewma_change": ewma - prior, "upward_cusum": cusum,
    }
    return {key: float(val) if val is not None else None for key, val in values.items()}


def window_end(issue: IssueContext):
    return issue.input_cutoff_utc.replace(second=0, microsecond=0) - DELAY * MINUTE


def minute_features(a, b, issue: IssueContext, snapshot_id: str, *, source=OPERATIONAL) -> FeatureRow:
    """Consume exactly 72 hours of closed, receipt-filtered slots ending at window_end."""
    if a.shape != (LOOKBACK,) or b.shape != (LOOKBACK,):
        raise ValueError("Expected a 72-hour pair of minute arrays")
    a = np.where(np.isfinite(a) & (a > 0), a, np.nan)
    b = np.where(np.isfinite(b) & (b > 0), b, np.nan)
    policy = SPEC.policy
    good = np.isfinite(b)
    indices = np.flatnonzero(good)
    last = window_end(issue) - (LOOKBACK - int(indices[-1])) * MINUTE if indices.size else None
    age = (issue.input_cutoff_utc - last - MINUTE) / MINUTE if last else None
    fractions = {"xrs_a": float(np.isfinite(a[-15:]).mean()), "xrs_b": float(good[-15:].mean())}
    reasons = []
    if source not in policy.approved_sources:
        reasons.append("unsupported_source")
    if age is None or age > policy.maximum_age_minutes:
        reasons.append("stale_observations" if age is not None else "no_visible_samples")
    if (fractions["xrs_b"] < policy.minimum_coverage or good[-60:].mean() < .6
            or good[-360:].mean() < .75 or good[-1440:].mean() < .90 or good.mean() < .90):
        reasons.append("insufficient_coverage")
    state = "unavailable" if reasons else "normal"
    values = dict.fromkeys(COLUMNS) if reasons else _values(a, b)
    if not reasons and (fractions["xrs_b"] < policy.normal_coverage or good.mean() < .98
                        or any(value is None for value in values.values())):
        reasons.append("partial_coverage")
        state = "degraded"
    quality = FeatureQuality(state=state, latest_sample_at_utc=last, latest_age_minutes=age, source=source,
                             coverage_by_band=fractions, reasons=tuple(reasons))
    return FeatureRow(issue_id=issue.issue_id, snapshot_id=snapshot_id, input_cutoff_utc=issue.input_cutoff_utc,
                      feature_schema_id=SPEC.feature_schema_id, quality_policy_id=policy.quality_policy_id,
                      values=values, quality=quality, quiet_at_issue=None)


def snapshot_features(snapshot: InputSnapshot, issue: IssueContext, spec: FeatureSpec) -> FeatureRow:
    if spec != SPEC:
        raise ValueError("Unknown temporal feature specification")
    end = window_end(issue)
    start = end - timedelta(minutes=LOOKBACK)
    rows = tuple(row for row in snapshot.eligible_observations(issue.input_cutoff_utc)
                 if start < row.bucket_end_utc <= end)
    source, segment, error, _ = source_segment(rows)
    a, b = np.full(LOOKBACK, np.nan), np.full(LOOKBACK, np.nan)
    if not error:
        for row in segment:
            if row.bucket_end_utc != row.sample_at_utc + MINUTE or (row.sample_at_utc - start) % MINUTE:
                raise ValueError("Invalid minute geometry")
            if row.quality_flags or row.flux_w_m2 is None:
                continue
            target = a if row.band == "xrs_a" else b
            target[(row.sample_at_utc - start) // MINUTE] = row.flux_w_m2
    return minute_features(a, b, issue, snapshot.snapshot_id, source=source)
