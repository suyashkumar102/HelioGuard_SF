"""Window coverage and quality decisions for the selected XRS source segment."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from helioguard.data.records import UtcTime
from helioguard.data.snapshots import BandCoverage, measure_coverage
from helioguard.data.xrs import Band, MINUTE, Observation


Source = tuple[str, str]
QualityState = Literal["normal", "degraded", "unavailable"]


class QualityPolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    quality_policy_id: str = Field(min_length=1)
    approved_sources: tuple[Source, ...] = Field(min_length=1)
    paired_sources: tuple[Source, ...] = ()
    required_bands: tuple[Band, ...] = ("xrs_b",)
    quality_window_minutes: int = Field(gt=0)
    minimum_coverage: float = Field(gt=0, le=1)
    normal_coverage: float = Field(gt=0, le=1)
    normal_gap_minutes: int = Field(ge=0)
    maximum_age_minutes: float = Field(gt=0, allow_inf_nan=False)
    window_gap_fraction: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def validate_thresholds(self) -> "QualityPolicy":
        if self.normal_coverage < self.minimum_coverage or "xrs_b" not in self.required_bands:
            raise ValueError("Quality gates require XRS-B and ordered coverage thresholds")
        if not set(self.paired_sources).issubset(self.approved_sources):
            raise ValueError("Paired-band features require explicitly approved sources")
        return self


class FeatureQuality(BaseModel):
    model_config = ConfigDict(frozen=True)

    state: QualityState
    latest_sample_at_utc: UtcTime | None
    coverage_by_band: dict[Band, float | None]
    source: Source | None = None
    latest_age_minutes: float | None = None
    longest_gap_by_band: dict[Band, int | None] | None = None
    source_changed: bool = False
    reasons: tuple[str, ...] = ()


def source_of(row: Observation) -> Source:
    return row.product_id, row.satellite_id


def source_segment(rows: tuple[Observation, ...]) -> tuple[Source | None, tuple[Observation, ...], str | None, bool]:
    """Select the current segment in a single logical stream and reset at a switch."""
    if not rows:
        return None, (), "no_visible_samples", False
    slots: dict[datetime, set[Source]] = {}
    for row in rows:
        slots.setdefault(row.bucket_end_utc, set()).add(source_of(row))
    newest = slots[max(slots)]
    if len(newest) != 1:
        return None, (), "ambiguous_source", False
    source = next(iter(newest))
    switch = max((time for time, sources in slots.items() if sources != {source}), default=None)
    segment = tuple(row for row in rows if source_of(row) == source and (switch is None or row.bucket_end_utc > switch))
    return source, segment, None, switch is not None


@dataclass(frozen=True)
class Window:
    minutes: int
    coverage: dict[Band, BandCoverage]
    signals: dict[Band, tuple[Observation, ...]]

    def fraction(self, band: Band) -> float:
        return self.coverage[band].unflagged_positive_minutes / self.minutes

    def supports(self, band: Band, policy: QualityPolicy) -> bool:
        return (self.fraction(band) >= policy.minimum_coverage
                and self.coverage[band].longest_unflagged_positive_gap_minutes <= self.minutes * policy.window_gap_fraction)


def window_at(rows: tuple[Observation, ...], end: datetime, minutes: int) -> Window:
    start = end - minutes * MINUTE
    inside = tuple(row for row in rows if start < row.bucket_end_utc <= end)
    coverage = measure_coverage(inside, start=start, end=end)
    signals: dict[Band, tuple[Observation, ...]] = {}
    for band in ("xrs_a", "xrs_b"):
        signals[band] = tuple(sorted(
            (row for row in inside if row.band == band and (row.flux_w_m2 or 0) > 0 and not row.quality_flags),
            key=lambda row: row.sample_at_utc,
        ))
    return Window(minutes, coverage, signals)


def assess_quality(
    source: Source | None, window: Window | None, cutoff: datetime, policy: QualityPolicy,
    *, source_error: str | None, source_changed: bool,
) -> FeatureQuality:
    if window is None:
        return FeatureQuality(state="unavailable", latest_sample_at_utc=None, coverage_by_band={"xrs_a": None, "xrs_b": None},
                              source=source, source_changed=source_changed, reasons=(source_error or "unsupported_source",))
    samples = window.signals["xrs_b"]
    latest = samples[-1] if samples else None
    age = (cutoff - latest.bucket_end_utc) / MINUTE if latest else None
    reasons = []
    state: QualityState = "normal"
    if any(window.fraction(band) < policy.minimum_coverage for band in policy.required_bands):
        state = "unavailable"
        reasons.append("insufficient_coverage")
    if age is None or age > policy.maximum_age_minutes:
        state = "unavailable"
        reasons.append("stale_observations" if age is not None else "no_usable_xrs_b")
    if state == "normal" and any(
        window.fraction(band) < policy.normal_coverage
        or window.coverage[band].longest_unflagged_positive_gap_minutes > policy.normal_gap_minutes
        for band in policy.required_bands
    ):
        state = "degraded"
        reasons.append("partial_coverage")
    if source_changed:
        reasons.append("source_transition")
    return FeatureQuality(state=state, latest_sample_at_utc=latest.sample_at_utc if latest else None,
                          coverage_by_band={band: window.fraction(band) for band in window.coverage},
                          source=source, latest_age_minutes=age, source_changed=source_changed,
                          longest_gap_by_band={band: value.longest_unflagged_positive_gap_minutes
                                               for band, value in window.coverage.items()}, reasons=tuple(reasons))
