"""Immutable, versioned XRS snapshots and issue-time selection."""

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from itertools import groupby
import json
from typing import Iterable, Literal

from pydantic import BaseModel, ConfigDict

from .events import AsOfEvent, merge_event_history
from .records import CoverageWindow
from .xrs import AvailabilityBasis, Band, MINUTE, Observation, XRSError, utc


class InputSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: Literal["0"] = "0"
    snapshot_id: str
    source_manifest_id: str
    availability_basis: Literal["observed", "reconstructed", "mixed"]
    observations: tuple[Observation, ...]
    events: tuple[AsOfEvent, ...] = ()
    event_history_coverage: Literal["verified", "unknown"] = "unknown"
    event_history_window: CoverageWindow | None = None

    def event_history_view(self, *, start: datetime, cutoff: datetime) -> dict:
        """Return a mapping ready for consumers of the v0 event-history fields."""
        start, cutoff = utc(start), utc(cutoff)
        window = self.event_history_window
        verified = self.event_history_coverage == "verified" and (
            window is None or window.verifies(start, cutoff, cutoff)
        )
        events = [event.model_dump(mode="json") for event in self.events
                  if event.available_at_utc <= cutoff and (window is None or event.catalog_id == window.catalog_id)]
        return {"events": events, "event_history_coverage": "verified" if verified else "unknown"}

    def eligible_observations(self, cutoff: datetime) -> tuple[Observation, ...]:
        """Return the highest visible revision, including flagged or missing values."""
        cutoff = utc(cutoff)
        selected: dict[tuple, Observation] = {}
        for row in self.observations:
            if row.bucket_end_utc > cutoff or row.available_at_utc > cutoff:
                continue
            current = selected.get(row.identity)
            if current is None or current.revision < row.revision:
                selected[row.identity] = row
        return tuple(selected[key] for key in sorted(selected))


def _measurement(row: Observation) -> tuple:
    return (row.flux_w_m2, row.quality_flags, row.native_quality_code, row.bucket_end_utc, row.availability_basis)


def _ordered_revisions(observations: Iterable[Observation]) -> tuple[Observation, ...]:
    ordered = sorted(observations, key=lambda row: (
        row.identity, row.available_at_utc, row.first_seen_at_utc or row.available_at_utc, row.raw_ref,
    ))
    revisions = []
    for identity, samples in groupby(ordered, key=lambda row: row.identity):
        previous = None
        revision = 0
        for available, group in groupby(samples, key=lambda row: row.available_at_utc):
            row = next(group)
            measurement = _measurement(row)
            if any(_measurement(other) != measurement for other in group):
                raise XRSError(f"Conflicting XRS measurements for {identity} at {available.isoformat()}")
            if measurement != previous:
                revisions.append(row.model_copy(update={"revision": revision}))
                previous = measurement
                revision += 1
    return tuple(revisions)


def build_snapshot(
    observations: Iterable[Observation], *, source_manifest_id: str, events: Iterable[AsOfEvent] = (),
    event_history_window: CoverageWindow | None = None,
    empty_availability_basis: AvailabilityBasis | Literal["mixed"] | None = None,
) -> InputSnapshot:
    """Build a content-addressed snapshot from normalized capture rows in any order."""
    if not source_manifest_id:
        raise ValueError("A source manifest ID is required")
    rows = _ordered_revisions(observations)
    history = merge_event_history(events)
    if not rows and not history and empty_availability_basis is None:
        raise ValueError("At least one observation or as-of event is required")
    bases = {row.availability_basis for row in rows} | {event.availability_basis for event in history}
    basis = bases.pop() if len(bases) == 1 else "mixed" if bases else empty_availability_basis
    snapshot = InputSnapshot(
        snapshot_id="", source_manifest_id=source_manifest_id, availability_basis=basis, observations=rows,
        events=history, event_history_window=event_history_window,
        event_history_coverage=event_history_window.state if event_history_window is not None else "unknown",
    )
    return seal_snapshot(snapshot)


def seal_snapshot(snapshot: InputSnapshot) -> InputSnapshot:
    """Assign a content identity while preserving previously normalized revisions."""
    excluded = {"snapshot_id"} if snapshot.event_history_window is not None else {"snapshot_id", "event_history_window"}
    payload = json.dumps(snapshot.model_dump(mode="json", exclude=excluded), sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode()
    return snapshot.model_copy(update={"snapshot_id": f"sha256:{sha256(payload).hexdigest()}"})


@dataclass(frozen=True)
class BandCoverage:
    expected_minutes: int
    present_minutes: int
    positive_minutes: int
    unflagged_positive_minutes: int
    longest_missing_run_minutes: int
    longest_unflagged_positive_gap_minutes: int
    flags: dict[str, int] = field(repr=False)


def measure_coverage(observations: Iterable[Observation], *, start: datetime, end: datetime) -> dict[Band, BandCoverage]:
    """Count slots in [start, end) for one product and one satellite; expect selected revisions."""
    start, end = utc(start), utc(end)
    if start >= end or any(time.second or time.microsecond for time in (start, end)):
        raise ValueError("Coverage window must be a nonempty interval on UTC minute boundaries")
    rows = {}
    sources = set()
    for row in observations:
        sources.add((row.product_id, row.satellite_id))
        key = row.band, row.sample_at_utc
        if key in rows:
            raise ValueError("Coverage requires one selected revision per sample")
        rows[key] = row
    if len(sources) > 1:
        raise ValueError("Coverage requires a single product and satellite")

    expected = (end - start) // MINUTE
    result = {}
    for band in ("xrs_a", "xrs_b"):
        present = positive = unflagged = missing_run = quality_gap = longest_missing = longest_quality_gap = 0
        flags: dict[str, int] = {}
        for offset in range(expected):
            row = rows.get((band, start + offset * MINUTE))
            present += row is not None
            has_signal = row is not None and row.flux_w_m2 is not None and row.flux_w_m2 > 0
            has_unflagged_signal = has_signal and not row.quality_flags
            positive += has_signal
            unflagged += has_unflagged_signal
            missing_run = missing_run + 1 if row is None else 0
            quality_gap = 0 if has_unflagged_signal else quality_gap + 1
            longest_missing = max(longest_missing, missing_run)
            longest_quality_gap = max(longest_quality_gap, quality_gap)
            if row is not None:
                for flag in row.quality_flags:
                    flags[flag] = flags.get(flag, 0) + 1
        result[band] = BandCoverage(expected, present, positive, unflagged, longest_missing, longest_quality_gap, flags)
    return result
