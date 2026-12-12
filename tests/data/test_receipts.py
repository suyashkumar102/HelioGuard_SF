from datetime import UTC, datetime, timedelta
import json

import pytest

from helioguard.data.events import SWPC_EVENTS_URL
from helioguard.data.receipts import (
    read_receipts, receipt_latency, record_capture, record_poll_failure, snapshot_from_receipts,
)
from helioguard.data.xrs import Capture, SWPC_BASE, XRSError


START = datetime(2020, 1, 1, 12, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
XRS_URL = f"{SWPC_BASE}/primary/xrays-6-hour.json"


def xrs(minute, flux):
    payload = [{"satellite": 18, "time_tag": START.isoformat(), "energy": "0.1-0.8nm", "flux": flux,
                "electron_contaminaton": False}]
    return Capture(XRS_URL, json.dumps(payload).encode(), START + minute * MINUTE)


def test_issue_seven_receipts_replay_in_original_order_after_restart(tmp_path):
    original, repeat, corrected = xrs(2, 1e-6), xrs(3, 1e-6), xrs(4, 2e-6)
    record_capture(tmp_path, original)
    before = snapshot_from_receipts(tmp_path, through=START + 3 * MINUTE)
    for capture in (corrected, repeat, original):
        record_capture(tmp_path, capture)
    record_poll_failure(tmp_path, url=XRS_URL, started_at=START + 4 * MINUTE,
                        failed_at=START + 5 * MINUTE, reason="feed_unavailable")
    assert len(read_receipts(tmp_path, through=START + 5 * MINUTE)) == 3
    assert len(list(tmp_path.glob("*.json"))) == 2
    failure = json.loads(next((tmp_path / "poll_failures").glob("*.json")).read_bytes())
    assert failure["coverage_state"] == "unknown"
    assert not snapshot_from_receipts(tmp_path, through=START + MINUTE).observations
    early = snapshot_from_receipts(tmp_path, through=START + 3 * MINUTE)
    assert early.snapshot_id == before.snapshot_id
    old = early.eligible_observations(START + 3 * MINUTE)[0]
    assert (old.revision, old.flux_w_m2, old.first_seen_at_utc) == (0, 1e-6, original.received_at_utc)
    late = snapshot_from_receipts(tmp_path, through=START + 5 * MINUTE)
    latest = late.eligible_observations(START + 5 * MINUTE)[0]
    assert (latest.revision, latest.flux_w_m2, latest.first_seen_at_utc) == (1, 2e-6, corrected.received_at_utc)
    assert receipt_latency(late)[0] == {
        "product_id": old.product_id, "satellite_id": "GOES-18", "band": "xrs_b",
        "sample_count": 1, "p50_seconds": 60.0, "p95_seconds": None,
    }


def test_conflicting_or_tampered_receipts_cannot_rebuild(tmp_path):
    record_capture(tmp_path, xrs(2, 1e-6))
    conflict = record_capture(tmp_path, xrs(2, 2e-6))
    with pytest.raises(XRSError, match="Conflicting XRS measurements"):
        snapshot_from_receipts(tmp_path, through=START + 2 * MINUTE)
    (tmp_path / conflict.file).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="body failed integrity verification"):
        snapshot_from_receipts(tmp_path, through=START + 2 * MINUTE)


def test_preliminary_event_revision_and_rolling_expiry_leave_history_intact(tmp_path):
    keys = {"type": "XRA", "observatory": "G18", "begin_datetime": "2020-01-01T11:00:00"}
    for minute, payload in [(2, [dict(keys, particulars1="C9.9")]), (3, [dict(keys, particulars1="M1.2")]), (4, [])]:
        record_capture(tmp_path, Capture(SWPC_EVENTS_URL, json.dumps(payload).encode(), START + minute * MINUTE))
    early = snapshot_from_receipts(tmp_path, through=START + 2 * MINUTE)
    assert [(row.revision, row.reported_class) for row in early.events] == [(0, "C9.9")]
    final = snapshot_from_receipts(tmp_path, through=START + 4 * MINUTE)
    assert [(row.revision, row.reported_class) for row in final.events] == [(0, "C9.9"), (1, "M1.2")]
    assert final.event_history_coverage == "unknown"
