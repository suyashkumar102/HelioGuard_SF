"""Public read conventions and point-in-time filtering."""

from datetime import UTC, datetime, timedelta
from typing import Any

SCHEMA_VERSION = "0"


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError("timestamp must include a UTC offset")
    return parsed.astimezone(UTC)


def iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def clock_key(value: datetime | str) -> str:
    """Fixed-width UTC text with chronological SQLite ordering, including fractions."""
    stamp = parse_utc(value) if isinstance(value, str) else value.astimezone(UTC)
    return stamp.isoformat(timespec="microseconds").replace("+00:00", "Z")


def envelope(**payload: Any) -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, **payload}


def pending_verification(run: dict) -> dict:
    return {
        "run_id": run["run_id"], "target_id": run["target_id"], "split_id": run["split_id"],
        "claim_state": "pending",
        "eligible_count": None, "issued_count": None, "verified_count": None, "positive_count": None,
        "reference_method": None, "reliability_method": None,
        "methods": {}, "paired_intervals": None, "quiet_summary": None, "reliability_bins": [],
    }


def replay_at(ledger, run: dict, cutoff: datetime, span: timedelta, *, scored: bool) -> dict:
    start = cutoff - span
    forecasts = ledger.forecast_history(run_id=run["run_id"], start=start, cutoff=cutoff, limit=512)
    forecast_ids = [item["forecast_id"] for item in forecasts]
    observations = ledger.observations_between(
        start, cutoff, cutoff=cutoff, stream=run["observation_stream"], limit=max(10_000, span // timedelta(seconds=30)),
    )
    return envelope(
        run_id=run["run_id"], replay_kind=run["replay_kind"], as_of_utc=iso_utc(cutoff),
        view="scored" if scored else "as_issued",
        observations=observations, forecasts=list(reversed(forecasts)),
        advisories=ledger.advisories_at(forecast_ids, cutoff),
        outcomes=ledger.outcomes_at(forecasts, cutoff) if scored else [],
    )
