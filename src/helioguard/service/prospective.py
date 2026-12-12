"""Verify eligible experimental forecasts against received daily SWPC editions."""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from helioguard.data.acquire import SWPC_EVENT_ARCHIVE, fetch_capture
from helioguard.data.bulletins import DAILY_CATALOG, read_daily_events
from helioguard.data.labels import CatalogEvent, build_outcome_label
from helioguard.data.receipts import record_capture
from helioguard.data.records import CoverageWindow, IssueContext
from helioguard.data.xrs import Capture

from .read import parse_utc
from .storage import Ledger


DAY = timedelta(days=1)


def edition_review_time(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), tzinfo=UTC) + 4 * DAY


def build_live_outcome(forecast: dict, editions: dict[date, Capture], *, as_of: datetime):
    """Use complete settled editions and actual receipt times. Missing editions stay pending."""
    issue = IssueContext.model_validate({
        name: forecast[name] for name in IssueContext.model_fields if name in forecast
    })
    end = parse_utc(forecast["horizon_end_utc"])
    days = (issue.issued_at_utc.date(), end.date())
    if not all(day in editions and edition_review_time(day) <= editions[day].received_at_utc <= as_of for day in days):
        return None
    events, refs = [], []
    for day in days:
        capture = editions[day]
        report = read_daily_events(capture, day.isoformat(), separate_onsets=True)
        if (capture.last_modified_at_utc is None or report.available_at_utc < edition_review_time(day) - DAY
                or not report.events or report.skipped_xra_reports
                or sum(b" XRA " in line for line in capture.body.splitlines()) != len(report.events)
                or any(event.peak_at_utc is None or event.end_at_utc is None for event in report.events)):
            return None
        refs.append(capture.sha256)
        events.extend(
            CatalogEvent.model_validate(dict(event.model_dump(), activity_state="settled",
                                             available_at_utc=capture.received_at_utc, availability_basis="observed"))
            for event in report.events
        )
    coverage = CoverageWindow(catalog_id=DAILY_CATALOG, start_at_utc=issue.issued_at_utc, end_at_utc=end,
                              available_at_utc=max(editions[day].received_at_utc for day in days), state="verified")
    version = "prospective-swpc-v1:" + sha256(":".join(refs).encode()).hexdigest()
    return build_outcome_label(issue, events, label_version=version, coverage=coverage, as_of=as_of)


def verify_pending(
    ledger: Ledger, run_id: str, capture_root: Path, *, clock: Callable[[], datetime], fetch=fetch_capture,
) -> dict:
    now = clock()
    forecasts = ledger.forecast_history(run_id=run_id, mode="live", start=now - 14 * DAY, cutoff=now, limit=337)
    # These two-week checks leave older records available for explicit research review.
    candidates = [row for row in forecasts if row.get("experimental_compatibility_sha256") and row["probability"] is not None
                  and edition_review_time(parse_utc(row["horizon_end_utc"]).date()) <= now]
    days = sorted({parse_utc(row[field]).date() for row in candidates for field in ("issued_at_utc", "horizon_end_utc")})
    captured, failed = {}, []
    for day in days:
        url = f"{SWPC_EVENT_ARCHIVE}/{day:%Y/%m}/{day:%Y%m%d}events.txt"
        try:
            capture = fetch(url)
        except (OSError, ValueError):
            failed.append(day.isoformat())
            continue
        record_capture(capture_root, capture)
        captured[day] = capture

    as_of = clock()
    published = 0
    for forecast in candidates:
        try:
            label = build_live_outcome(forecast, captured, as_of=as_of)
        except ValueError:
            continue
        if label is None or label.state != "verified":
            continue
        with ledger.transaction(write=True):
            existing = ledger.outcomes_at([forecast], as_of)
            if existing and existing[0]["label"]["label_version"] == label.label_version:
                continue
            # Use receipt versions for the revision key so a later return to
            # earlier contents can be represented without altering old reads.
            revision = f"{label.label_version}:{label.mature_at_utc.isoformat()}"
            ledger.add_outcome_revision(forecast["forecast_id"], revision, label.model_dump(mode="json"),
                                        verified_at=as_of)
            published += 1
    return {"eligible_for_edition_review": len(candidates), "outcomes_published": published,
            "archive_days_requested": len(days), "unavailable_days": failed}
