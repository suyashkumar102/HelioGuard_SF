"""Point-in-time event history from observed, preliminary SWPC reports."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from itertools import groupby
import json
from math import isfinite
import re
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .records import UtcTime
from .xrs import AvailabilityBasis, Capture, utc


SWPC_EDITED_CATALOG = "noaa-swpc-edited-events"
SWPC_EVENTS_URL = "https://services.swpc.noaa.gov/json/edited_events.json"
CLASS_PATTERN = re.compile(r"([ABCMX])(\d+(?:\.\d+)?)")


def is_m1_plus(reported_class: str | None) -> bool | None:
    match = CLASS_PATTERN.fullmatch((reported_class or "").strip().upper())
    if match is None:
        return None
    letter, number = match.groups()
    magnitude = float(number)
    if not isfinite(magnitude) or magnitude <= 0:
        return None
    return letter == "X" or (letter == "M" and magnitude >= 1)


class EventRevision(BaseModel):
    model_config = ConfigDict(frozen=True)

    event_id: str = Field(min_length=1)
    catalog_id: str = Field(min_length=1)
    onset_at_utc: UtcTime
    available_at_utc: UtcTime
    availability_basis: AvailabilityBasis
    revision: int = Field(default=0, ge=0)
    reported_class: str | None
    activity_state: Literal["ongoing", "settled", "unknown"]
    peak_at_utc: UtcTime | None = None
    end_at_utc: UtcTime | None = None
    raw_ref: str | None = None
    source_satellite: str | None = None
    region: str | None = None

    @model_validator(mode="after")
    def validate_clocks(self) -> "EventRevision":
        times = (self.onset_at_utc, self.peak_at_utc, self.end_at_utc)
        known = [time for time in times if time is not None]
        if known != sorted(known) or known[-1] > self.available_at_utc:
            raise ValueError("Event timestamps must be ordered and known by availability")
        return self

    @property
    def identity(self) -> tuple[str, str]:
        return self.catalog_id, self.event_id


class AsOfEvent(EventRevision):
    """Only facts actually present in the report available at this revision."""


Revision = TypeVar("Revision", bound=EventRevision)


def latest_event_versions(events: Iterable[Revision], cutoff: datetime) -> tuple[tuple[Revision, ...], tuple[Revision, ...]]:
    """Return one row per visible identity and retain contradictory latest rows separately."""
    cutoff = utc(cutoff)
    versions: dict[tuple[str, str], tuple[datetime, int]] = {}
    latest: dict[tuple[str, str], set[Revision]] = {}
    for event in events:
        if event.available_at_utc > cutoff:
            continue
        version = event.available_at_utc, event.revision
        if event.identity not in versions or version > versions[event.identity]:
            versions[event.identity] = version
            latest[event.identity] = {event}
        elif version == versions[event.identity]:
            latest[event.identity].add(event)
    resolved, conflicts = [], []
    for identity in sorted(latest):
        rows = sorted(latest[identity], key=lambda row: row.model_dump_json())
        (resolved if len(rows) == 1 else conflicts).extend(rows)
    return tuple(resolved), tuple(conflicts)


def quiet_at_cutoff(
    events: Iterable[AsOfEvent], cutoff: datetime, *, lookback: timedelta, coverage_verified: bool,
) -> bool | None:
    """Whether there is verified history with no known strong onset or ongoing strong event."""
    cutoff = utc(cutoff)
    if lookback <= timedelta():
        raise ValueError("Quiet lookback must be positive")
    start = cutoff - lookback
    latest, conflicts = latest_event_versions(events, cutoff)
    unknown = not coverage_verified
    for event in latest:
        if event.onset_at_utc <= start and event.activity_state != "ongoing":
            continue
        strong = is_m1_plus(event.reported_class)
        if strong is True:
            return False
        unknown |= strong is None
    unknown |= any(event.onset_at_utc > start or event.activity_state == "ongoing" for event in conflicts)
    return None if unknown else True


def _swpc_time(value: str | None) -> datetime | None:
    if not value:
        return None
    stamp = datetime.fromisoformat(value)
    return stamp.replace(tzinfo=UTC) if stamp.tzinfo is None else utc(stamp)


def read_edited_events(capture: Capture) -> tuple[AsOfEvent, ...]:
    """Parse SWPC XRA report records at measured receipt; the product is preliminary."""
    rows = json.loads(capture.body)
    if not isinstance(rows, list):
        raise ValueError("SWPC edited events must contain a JSON list")
    result = []
    for index, row in enumerate(rows):
        try:
            if row["type"] != "XRA":
                continue
            onset = _swpc_time(row["begin_datetime"])
            satellite = row["observatory"].strip()
            if onset is None or not satellite:
                raise ValueError("XRA onset and observatory are required")
            end = _swpc_time(row.get("end_datetime"))
            result.append(AsOfEvent(
                catalog_id=SWPC_EDITED_CATALOG,
                event_id=f"{satellite}:{onset.isoformat()}",
                onset_at_utc=onset,
                peak_at_utc=_swpc_time(row.get("max_datetime")),
                end_at_utc=end,
                available_at_utc=capture.received_at_utc,
                availability_basis="observed",
                activity_state="unknown",
                reported_class=(row.get("particulars1") or "").strip().upper() or None,
                source_satellite=satellite,
                region=str(row["region"]) if row.get("region") else None,
                raw_ref=capture.raw_ref,
            ))
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Invalid SWPC edited event row {index}: {error}") from error
    return tuple(result)


def merge_event_history(events: Iterable[AsOfEvent]) -> tuple[AsOfEvent, ...]:
    """Number observed changes, retaining the first receipt of each consecutive report state."""
    ordered = sorted(events, key=lambda event: (event.identity, event.available_at_utc, event.model_dump_json()))
    result = []
    for _, group in groupby(ordered, key=lambda event: event.identity):
        previous = frozenset()
        revision = 0
        for _, simultaneous in groupby(group, key=lambda event: event.available_at_utc):
            states = {}
            for event in simultaneous:
                state = (event.onset_at_utc, event.reported_class, event.activity_state, event.peak_at_utc,
                         event.end_at_utc, event.source_satellite, event.region, event.availability_basis)
                states.setdefault(state, event)
            current = frozenset(states)
            if current != previous:
                result.extend(event.model_copy(update={"revision": revision}) for event in states.values())
                previous = current
                revision += 1
    return tuple(result)
