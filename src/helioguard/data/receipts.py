"""Retain SWPC payloads, local receipt clocks and failed polls for point-in-time replay."""

from argparse import ArgumentParser
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from statistics import quantiles
from tempfile import NamedTemporaryFile
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .events import AsOfEvent, SWPC_EVENTS_URL, merge_event_history, read_edited_events
from .records import UtcTime
from .snapshots import InputSnapshot, build_snapshot
from .xrs import Capture, read_swpc, utc


class Receipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    url: str
    file: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int = Field(ge=0)
    received_at_utc: UtcTime
    last_modified_at_utc: UtcTime | None = None
    state: Literal["accepted", "rejected"] = "accepted"

    def read(self, root: Path) -> Capture:
        # The hash determines the path, including for pre-v1 manifests.
        if self.file != f"{self.sha256}.json":
            raise ValueError("Receipt file name does not match its SHA-256")
        payload = (root / self.file).read_bytes()
        capture = Capture(self.url, payload, self.received_at_utc, self.last_modified_at_utc)
        if len(payload) != self.bytes or capture.sha256 != self.sha256:
            raise ValueError(f"Receipt body failed integrity verification: {self.sha256}")
        return capture


def persist_once(path: Path, body: bytes) -> None:
    """Publish a complete file under its content-derived identity."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != body:
            raise ValueError(f"Content-addressed path already contains different bytes: {path.name}")
        return
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as handle:
        handle.write(body)
        temporary = Path(handle.name)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def record_capture(root: Path, capture: Capture, *, state: Literal["accepted", "rejected"] = "accepted") -> Receipt:
    receipt = Receipt(
        url=capture.url, file=f"{capture.sha256}.json", sha256=capture.sha256, bytes=len(capture.body),
        received_at_utc=capture.received_at_utc, last_modified_at_utc=capture.last_modified_at_utc, state=state,
    )
    persist_once(root / receipt.file, capture.body)
    metadata = receipt.model_dump_json().encode()
    persist_once(root / "receipts" / f"{sha256(metadata).hexdigest()}.json", metadata)
    return receipt


def record_poll_failure(
    root: Path, *, url: str, started_at: datetime, failed_at: datetime,
    reason: Literal["feed_unavailable", "invalid_payload", "conflicting_observations"],
) -> None:
    """Record the polling interval with unknown coverage on the local clock."""
    started_at, failed_at = utc(started_at), utc(failed_at)
    if failed_at < started_at:
        raise ValueError("A failed poll cannot end before it began")
    record = {
        "schema_version": "1", "url": url, "started_at_utc": started_at.isoformat(),
        "failed_at_utc": failed_at.isoformat(), "coverage_state": "unknown", "reason": reason,
    }
    metadata = json.dumps(record, sort_keys=True).encode()
    persist_once(root / "poll_failures" / f"{sha256(metadata).hexdigest()}.json", metadata)


def read_receipts(root: Path, *, through: datetime, since: datetime | None = None) -> tuple[Receipt, ...]:
    """Read receipt metadata in completed-receipt order, up to the inclusive cutoff."""
    through = utc(through)
    since = None if since is None else utc(since)
    if since is not None and since > through:
        raise ValueError("Receipt range ends before it starts")
    selected = set()
    for path in (root / "receipts").glob("*.json"):
        metadata = path.read_bytes()
        receipt = Receipt.model_validate_json(metadata)
        if "schema_version" in json.loads(metadata) and path.stem != sha256(metadata).hexdigest():
            raise ValueError(f"Receipt metadata failed integrity verification: {path.name}")
        if receipt.received_at_utc <= through and (since is None or since <= receipt.received_at_utc):
            selected.add(receipt)
    return tuple(sorted(selected, key=lambda row: (row.received_at_utc, row.url, row.sha256, row.model_dump_json())))


def snapshot_from_receipts(root: Path, *, through: datetime, since: datetime | None = None) -> InputSnapshot:
    """Rebuild eligible history and number revisions from the original clocks."""
    observations, events = [], []
    through = utc(through)
    for receipt in read_receipts(root, through=through, since=since):
        if receipt.state != "accepted":
            continue
        capture = receipt.read(root)
        if receipt.url == SWPC_EVENTS_URL:
            events.extend(read_edited_events(capture))
        else:
            observations.extend(row for row in read_swpc(capture) if row.bucket_end_utc <= through)
    return build_snapshot(
        observations, events=events, source_manifest_id="swpc-receipts-v1", empty_availability_basis="observed",
    )


def event_history_from_receipts(root: Path, *, through: datetime, since: datetime) -> tuple[AsOfEvent, ...]:
    """Reconstruct preliminary event revisions without treating report expiry as withdrawal."""
    return merge_event_history(
        event for receipt in read_receipts(root, through=through, since=since)
        if receipt.state == "accepted" and receipt.url == SWPC_EVENTS_URL
        for event in read_edited_events(receipt.read(root))
    )


def receipt_latency(snapshot: InputSnapshot) -> list[dict]:
    """Summarize measured delay from bucket closure to first accepted receipt by source and band."""
    delays: dict[tuple[str, str, str], list[float]] = {}
    for row in snapshot.observations:
        if row.revision or row.first_seen_at_utc is None or row.availability_basis != "observed":
            continue
        lag = (row.first_seen_at_utc - row.bucket_end_utc).total_seconds()
        if lag >= 0:
            delays.setdefault((row.product_id, row.satellite_id, row.band), []).append(lag)
    return [
        {"product_id": source[0], "satellite_id": source[1], "band": source[2], "sample_count": len(lags),
         "p50_seconds": quantiles(lags, n=2, method="inclusive")[0] if len(lags) > 1 else lags[0],
         "p95_seconds": quantiles(lags, n=100, method="inclusive")[94] if len(lags) > 1 else None}
        for source, lags in sorted(delays.items())
    ]


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture_root", type=Path)
    parser.add_argument("--since", type=datetime.fromisoformat, required=True)
    parser.add_argument("--through", type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    snapshot = snapshot_from_receipts(args.capture_root, since=args.since, through=args.through)
    print(json.dumps({
        "snapshot_id": snapshot.snapshot_id, "availability_basis": snapshot.availability_basis,
        "since_utc": utc(args.since).isoformat(), "through_utc": utc(args.through).isoformat(),
        "measurement": "Sample age at first local receipt, including backfill in a rolling response",
        "first_receipt_latency": receipt_latency(snapshot),
    }, indent=2))


if __name__ == "__main__":
    main()
