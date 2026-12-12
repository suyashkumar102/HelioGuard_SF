"""Read the preserved daily SWPC report edition at its documented creation clock."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import re

from .events import AsOfEvent, is_m1_plus
from .xrs import Capture


DAILY_CATALOG = "noaa-swpc-daily-edited-events"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
CLOCK = re.compile(r"([AU]?)([0-9]{2})([0-9]{2})")


@dataclass(frozen=True)
class DailyEvents:
    available_at_utc: datetime
    events: tuple[AsOfEvent, ...]
    skipped_xra_reports: int


def read_daily_events(capture: Capture, expected_date: str, *, separate_onsets: bool = False) -> DailyEvents:
    """Use the archived edition clock, never event time, as reconstructed availability."""
    lines = capture.body.decode("ascii", errors="replace").splitlines()
    if len(lines) < 3:
        raise ValueError(f"Incomplete SWPC edition for {expected_date}")
    created = re.fullmatch(r":Created: (\d{4}) ([A-Z][a-z]{2}) (\d{1,2}) (\d{2})(\d{2}) UT", lines[1].strip())
    midnight = datetime.fromisoformat(expected_date).replace(tzinfo=UTC)
    if (created is None or lines[0].strip() != f":Product: {midnight:%Y%m%d}events.txt"
            or lines[2].strip() != f":Date: {midnight:%Y %m %d}"):
        raise ValueError(f"Unexpected SWPC edition headers for {expected_date}")
    year, month, day, hour, minute = created.groups()
    edition = datetime(int(year), MONTHS.index(month) + 1, int(day), int(hour), int(minute), tzinfo=UTC)
    if not midnight <= edition <= capture.received_at_utc:
        raise ValueError(f"SWPC edition creation is inconsistent for {expected_date}")
    available = max(edition, capture.last_modified_at_utc or edition)
    if available > capture.received_at_utc:
        raise ValueError("SWPC archived modification time follows receipt")

    events = {}
    conflicts = set()
    skipped = 0
    for line in lines[3:]:
        fields = [field for field in line.split() if field != "+"]
        if len(fields) < 7 or fields[6] != "XRA" or line.startswith("#"):
            continue
        try:
            identifier, start, peak, end, satellite = fields[:5]
            if len(fields) < 9 or fields[7] != "1-8A" or is_m1_plus(fields[8]) is None:
                raise ValueError("Unrecognized XRA class or band")
            onset = _event_time(midnight, start)
            if onset is None or onset >= midnight + timedelta(days=1):
                raise ValueError("Missing or invalid daily onset")
            peak_at = _event_time(midnight, peak, after=onset)
            end_at = _event_time(midnight, end, after=peak_at or onset)
            # A daily report's group number sometimes spans several XRA onsets.
            identity = f"{expected_date}:{identifier}:{satellite}"
            if separate_onsets:
                identity += f":{onset:%H%M}"
            event = AsOfEvent(
                event_id=identity, catalog_id=DAILY_CATALOG,
                onset_at_utc=onset, peak_at_utc=peak_at, end_at_utc=end_at, available_at_utc=available,
                availability_basis="reconstructed", reported_class=fields[8], activity_state="unknown",
                source_satellite=satellite, raw_ref=capture.raw_ref,
            )
        except ValueError:
            skipped += 1
            continue
        previous = events.get(event.event_id)
        if previous is not None and previous != event:
            conflicts.add(event.event_id)
        events[event.event_id] = event
    return DailyEvents(available, tuple(row for key, row in sorted(events.items()) if key not in conflicts),
                       skipped + len(conflicts))


def _event_time(day: datetime, value: str, *, after: datetime | None = None) -> datetime | None:
    match = CLOCK.fullmatch(value)
    if match is None or match[1] == "U":
        return None
    hour, minute = int(match[2]), int(match[3])
    if minute > 59 or hour > 24 or (hour == 24 and minute > 0):
        raise ValueError("Invalid SWPC time")
    stamp = day + timedelta(hours=hour, minutes=minute)
    if after is not None and stamp < after:
        stamp += timedelta(days=1)
    return stamp
