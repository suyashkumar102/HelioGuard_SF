"""Read the frozen development run without importing anything into the live ledger."""

from datetime import datetime, timedelta
from hashlib import sha256
import json
import lzma
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from helioguard.service.read import envelope, iso_utc, parse_utc
from helioguard.service.storage import Ledger

RUN = "goes18-research-4e5f108087050724"
BUNDLE = Path(__file__).resolve().parents[1] / "demo"
_lock = Lock()
_directory: TemporaryDirectory | None = None


def _unpack(folder: Path, output: Path) -> None:
    metadata = json.loads((folder / "manifest.json").read_bytes())
    archive = folder / "research.xz"
    if (metadata["run"] != RUN or archive.stat().st_size != metadata["bytes"]
            or sha256(archive.read_bytes()).hexdigest() != metadata["sha256"]):
        raise ValueError("Research checkpoint checksum mismatch")
    with lzma.open(archive) as source, output.open("xb") as target:
        while chunk := source.read(1024 * 1024):
            if target.tell() + len(chunk) > metadata["database_bytes"]:
                raise ValueError("Oversized checkpoint")
            target.write(chunk)
        if target.tell() != metadata["database_bytes"]:
            raise ValueError("Incomplete checkpoint")


def research_ledger() -> Ledger:
    global _directory
    with _lock:
        if _directory is None:
            folder = TemporaryDirectory(prefix="helioguard-")
            try:
                _unpack(BUNDLE, Path(folder.name) / "study.db")
            except (OSError, ValueError, KeyError, TypeError, EOFError, lzma.LZMAError) as exc:
                folder.cleanup()
                raise OSError("Research checkpoint unavailable") from exc
            _directory = folder
        return Ledger(Path(_directory.name) / "study.db", read_only=True)


def case_at(ledger: Ledger, slug: str, cursor: datetime | None, *, scored: bool) -> dict | None:
    row = ledger.connection.execute(
        """SELECT f.payload, c.persistence, c.event FROM cases c
           JOIN forecasts f USING(forecast_id) WHERE c.slug=? AND f.run_id=?""", (slug, RUN),
    ).fetchone()
    if row is None:
        return None
    forecast = json.loads(row["payload"])
    issue = parse_utc(forecast["issued_at_utc"])
    cutoff = parse_utc(forecast["input_cutoff_utc"])
    if cursor is not None and cursor < issue:
        raise ValueError("case cursor precedes the forecast")
    # End of the last target day plus three complete days for the archived SWPC edition.
    horizon = parse_utc(forecast["horizon_end_utc"])
    review = horizon.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=4)
    result = None
    if scored and cursor is not None and cursor >= review:
        outcomes = ledger.outcomes_at([forecast], cursor)
        if outcomes and outcomes[0]["label"]["state"] == "verified":
            event = json.loads(row["event"])
            if (event["event_id"] in outcomes[0]["label"]["event_ids"]
                    and parse_utc(event["available_at_utc"]) <= cursor
                    and issue < parse_utc(event["onset_at_utc"]) <= horizon):
                result = {"outcome": outcomes[0], "event": event}
    observations = ledger.observations_between(
        cutoff - timedelta(hours=6, minutes=4), cutoff, cutoff=cutoff, stream=RUN, limit=720,
    )
    return envelope(
        slug=slug, forecast=forecast, observations=observations,
        persistence_probability=row["persistence"], review_at_utc=iso_utc(review),
        threshold=ledger.verification(RUN)["study"]["threshold"], result=result,
    )
