"""Data-lock and point-in-time archive regressions with synthetic source shapes."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
import io

from helioguard.data import acquire
from helioguard.data.archive_development import _verification_reason
from helioguard.data.bulletins import read_daily_events
from helioguard.data.snapshots import build_snapshot
from helioguard.data.xrs import Capture, MINUTE


def test_restore_checks_original_digest_before_writing(tmp_path, monkeypatch):
    expected = b"original bytes"
    current = b"later edition"
    capture = Capture("https://noaa.example/xrs", current, datetime(2026, 1, 1, tzinfo=UTC))
    monkeypatch.setattr(acquire, "fetch_capture", lambda url: capture)
    entry = {"file": "primary-warm.json", "sha256": sha256(expected).hexdigest(), "url": capture.url}
    assert acquire.restore([entry], tmp_path) == ["primary-warm.json: upstream bytes differ from pinned SHA-256"]
    path = tmp_path / entry["file"]
    assert not path.exists()
    monkeypatch.setattr(acquire, "fetch_capture", lambda url: Capture(url, expected, capture.received_at_utc))
    assert acquire.restore([entry], tmp_path) == []
    assert path.read_bytes() == expected


def test_capture_fetch_retries_transient_event_feed(monkeypatch):
    calls = 0

    class Response(io.BytesIO):
        headers = {}

    def flaky_open(request, timeout):
        nonlocal calls
        calls += 1
        if calls < 3:
            raise OSError("temporary outage")
        return Response(b"event feed")

    monkeypatch.setattr(acquire, "urlopen", flaky_open)
    monkeypatch.setattr(acquire, "sleep", lambda seconds: None)
    result = acquire.fetch_capture("https://noaa.example/events", timeout=2, retries=2, backoff_seconds=.25)

    assert result.body == b"event feed" and calls == 3


def test_preserved_bulletin_uses_edition_clock_and_marks_history_unknown():
    created = datetime(2024, 5, 13, 3, 57, tzinfo=UTC)
    modified = created + timedelta(seconds=6)
    capture = Capture("https://noaa.example/report", b""":Product: 20240510events.txt
:Created: 2024 May 13 0357 UT
:Date: 2024 05 10
 1160 +     2359   0001      0003  G16  5   XRA  1-8A      M1.3    9.6E-03   3664
""", datetime(2026, 1, 1, tzinfo=UTC), modified)
    bulletin = read_daily_events(capture, "2024-05-10")
    event = bulletin.events[0]
    assert event.available_at_utc == modified
    assert (event.peak_at_utc.day, event.end_at_utc.day) == (11, 11)
    assert event.availability_basis == "reconstructed" and event.activity_state == "unknown"
    snapshot = build_snapshot((), source_manifest_id="synthetic-bulletin", events=bulletin.events)
    assert snapshot.event_history_view(start=event.onset_at_utc, cutoff=created)["events"] == []
    visible = snapshot.event_history_view(start=event.onset_at_utc, cutoff=modified)
    assert visible["event_history_coverage"] == "unknown" and len(visible["events"]) == 1


def test_archival_negative_requires_complete_clean_irradiance_and_no_strong_signal():
    start = datetime(2024, 5, 10, tzinfo=UTC)
    end = start + timedelta(days=1)
    slots = {start + i * MINUTE: 1e-7 for i in range(1441)}
    assert _verification_reason(start, end, [], slots, {}) is None
    slots[end] = 1e-5
    assert _verification_reason(start, end, [], slots, {}) == "strong_flux_without_new_catalog_onset"
    del slots[end]
    assert _verification_reason(start, end, [], slots, {}) == "incomplete_xrs_b_horizon"
