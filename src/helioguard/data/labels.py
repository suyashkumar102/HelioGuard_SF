"""Native onset targets from a pinned verification catalog, separate from predictors."""

from collections.abc import Iterable, Mapping
import csv
from datetime import UTC, datetime, timedelta
import io
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .events import EventRevision, is_m1_plus, latest_event_versions
from .records import CoverageWindow, IssueContext, UtcTime
from .xrs import Capture, utc


HORIZON = timedelta(hours=24)


class CatalogEvent(EventRevision):
    """Verification candidate. Do not place retrospective classes in event history."""


class OutcomeLabel(BaseModel):
    model_config = ConfigDict(frozen=True)

    issue_id: str
    target_id: str
    label_version: str = Field(min_length=1)
    horizon_end_utc: UtcTime
    state: Literal["pending", "verified", "unverifiable"]
    mature_at_utc: UtcTime | None = None
    y: Literal[0, 1] | None = None
    event_ids: tuple[str, ...] = ()
    reason: str | None = None

    @model_validator(mode="after")
    def validate_state(self) -> "OutcomeLabel":
        if self.state == "verified":
            if self.y is None or self.mature_at_utc is None or bool(self.event_ids) != bool(self.y):
                raise ValueError("Verified labels require maturity and matching outcome evidence")
        elif self.y is not None:
            raise ValueError("Only verified labels carry a binary outcome")
        if self.mature_at_utc is not None and self.mature_at_utc < self.horizon_end_utc:
            raise ValueError("Label maturity cannot precede the forecast horizon end")
        return self


def build_outcome_label(
    issue: IssueContext, events: Iterable[CatalogEvent], *, label_version: str,
    coverage: CoverageWindow, as_of: datetime, aliases: Mapping[str, str] | None = None,
) -> OutcomeLabel:
    """Label (actual issuance, issuance + 24h] using only visible verification evidence."""
    as_of = utc(as_of)
    start = issue.issued_at_utc
    horizon = start + HORIZON
    fields = dict(issue_id=issue.issue_id, target_id=issue.target_id, label_version=label_version,
                  horizon_end_utc=horizon)
    if as_of < max(horizon, coverage.available_at_utc):
        return OutcomeLabel(**fields, state="pending")

    aliases = aliases or {}
    visible = [event for event in events
               if event.catalog_id == coverage.catalog_id and event.available_at_utc <= as_of]
    # A correction that retracts an onset from the window is evidence for the
    # revised label. Its availability still bounds when that label was known.
    affected_ids = {aliases.get(event.event_id, event.event_id) for event in visible
                    if start < event.onset_at_utc <= horizon}
    latest, conflicts = latest_event_versions(
        (event for event in visible if aliases.get(event.event_id, event.event_id) in affected_ids), as_of,
    )
    mature_at = max(horizon, coverage.available_at_utc, *(event.available_at_utc for event in latest + conflicts))
    strong = set()
    unresolved = False
    by_event: dict[str, tuple[datetime, bool | None]] = {}
    conflicting = bool(conflicts)
    for event in latest:
        event_id = aliases.get(event.event_id, event.event_id)
        positive = is_m1_plus(event.reported_class)
        revision_value = (event.onset_at_utc, positive)
        if event_id in by_event and by_event[event_id] != revision_value:
            conflicting = True
        by_event[event_id] = revision_value
        if start < event.onset_at_utc <= horizon:
            if event.activity_state != "settled" or positive is None:
                unresolved = True
            elif positive:
                strong.add(event_id)
    event_ids = tuple(sorted(strong))

    if not coverage.verifies(start, horizon, as_of):
        return OutcomeLabel(**fields, state="unverifiable", mature_at_utc=mature_at, event_ids=event_ids,
                            reason="missing_verification_coverage")
    if conflicting:
        return OutcomeLabel(**fields, state="unverifiable", mature_at_utc=mature_at, event_ids=event_ids,
                            reason="conflicting_event_revisions")
    if unresolved:
        return OutcomeLabel(**fields, state="pending", event_ids=event_ids, reason="event_class_unsettled")
    return OutcomeLabel(**fields, state="verified", mature_at_utc=mature_at, y=int(bool(event_ids)), event_ids=event_ids)


def _catalog_time(value: str) -> datetime | None:
    if not value:
        return None
    stamp = datetime.fromisoformat(value)
    return stamp.replace(tzinfo=UTC) if stamp.tzinfo is None else utc(stamp)


def read_noaa_composite(capture: Capture, *, catalog_id: str, revision: int = 0) -> tuple[CatalogEvent, ...]:
    """Read a pinned NCEI composite CSV at receipt; no historical publication time is implied."""
    rows = csv.DictReader(io.StringIO(capture.body.decode("utf-8-sig")))
    required = {"flare_id", "start_time", "time", "end_time", "flare_class", "xrsb_irrad_source"}
    if not required.issubset(rows.fieldnames or ()):
        raise ValueError("Missing NCEI composite event fields")
    result = []
    for index, row in enumerate(rows, start=2):
        try:
            result.append(CatalogEvent(
                event_id=row["flare_id"], catalog_id=catalog_id, revision=revision,
                onset_at_utc=_catalog_time(row["start_time"]), peak_at_utc=_catalog_time(row["time"]),
                end_at_utc=_catalog_time(row["end_time"]),
                reported_class=row["flare_class"].strip().upper() or None,
                source_satellite=row["xrsb_irrad_source"] or None, region=row.get("active_region") or None,
                available_at_utc=capture.received_at_utc, availability_basis="observed",
                activity_state="settled", raw_ref=capture.raw_ref,
            ))
        except (AttributeError, TypeError, ValueError) as error:
            raise ValueError(f"Invalid NCEI composite event at CSV line {index}: {error}") from error
    return tuple(result)
