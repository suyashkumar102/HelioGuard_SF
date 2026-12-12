from datetime import UTC, datetime, timedelta
from hashlib import sha256
import io
import json

import pytest

from helioguard.data import xrs


START = datetime(2026, 12, 10, 12, tzinfo=UTC)


def capture(rows, received=START + timedelta(minutes=3)):
    return xrs.Capture("https://example.test/xrs", json.dumps(rows).encode(), received)


def sample(**changes):
    return {"time_tag": START.isoformat(), "satellite": 18, "energy": "0.1-0.8nm", "flux": 2e-7,
            "observed_flux": 3e-7, "electron_contaminaton": True} | changes


def test_swpc_maps_units_bands_flags_and_clock_fields():
    second = sample(energy="0.05-0.4nm", flux=0)
    del second["electron_contaminaton"]
    third = sample(flux=None)
    raw = capture([sample(time_tag="2026-12-10T17:30:00+05:30"), second, third])
    b, a, missing = xrs.read_swpc(raw)
    assert b.satellite_id == "GOES-18"
    assert b.band == "xrs_b" and a.band == "xrs_a"
    assert b.sample_at_utc == START
    assert b.bucket_end_utc == START + timedelta(minutes=1)
    assert b.available_at_utc == b.first_seen_at_utc == raw.received_at_utc
    assert b.published_at_utc is None
    assert b.raw_ref == raw.raw_ref
    assert b.flux_w_m2 == 2e-7
    assert b.quality_flags == ("electron_contamination",)
    assert a.flux_w_m2 == 0 and a.quality_flags == ("zero_flux", "contamination_unknown")
    assert missing.flux_w_m2 is None and "missing_flux" in missing.quality_flags


@pytest.mark.parametrize("payload", [b"<html>", b"{}", b"[]", b"[{}]", b"[null]"])
def test_swpc_rejects_unusable_response(payload):
    with pytest.raises(xrs.XRSError, match="SWPC"):
        xrs.read_swpc(xrs.Capture("https://example.test/xrs", payload, START))


@pytest.mark.parametrize("changes", [
    {"time_tag": "2026-12-10T12:00:00"}, {"time_tag": "2026-12-10T12:00:31Z"},
    {"flux": "bad"}, {"energy": "unknown"}, {"satellite": True}, {"electron_contaminaton": "false"},
])
def test_swpc_rejects_malformed_row(changes):
    with pytest.raises(xrs.XRSError, match="Invalid SWPC row 0"):
        xrs.read_swpc(capture([sample(**changes)]))


def test_swpc_fetch_preserves_raw_response_and_uses_bounded_read(monkeypatch):
    class Response(io.BytesIO):
        headers = {"Last-Modified": "Thu, 10 Dec 2026 12:00:00 GMT"}

        def read(self, size):
            assert size == xrs.MAX_SWPC_BYTES + 1
            return super().read(size)

    def open_feed(url, timeout):
        assert url.endswith("/secondary/xrays-7-day.json")
        assert timeout == 2
        return Response(b"feed")

    monkeypatch.setattr(xrs, "urlopen", open_feed)
    result = xrs.fetch_swpc(role="secondary", warm_start=True, timeout=2)
    assert result.last_modified_at_utc == START
    assert result.body == b"feed"
    assert result.raw_ref == f"sha256:{sha256(b'feed').hexdigest()}"
    monkeypatch.setattr(xrs, "MAX_SWPC_BYTES", 3)
    with pytest.raises(xrs.XRSError, match="exceeds"):
        xrs.fetch_swpc(role="secondary", warm_start=True, timeout=2)


def test_swpc_timeout_reports_feed_failure(monkeypatch):
    def timeout_feed(url, timeout):
        assert url.endswith("/primary/xrays-6-hour.json")
        raise TimeoutError("timed out")

    monkeypatch.setattr(xrs, "urlopen", timeout_feed)
    with pytest.raises(xrs.XRSError, match="timed out"):
        xrs.fetch_swpc()


def test_swpc_fetch_retries_with_bounded_backoff(monkeypatch):
    attempts = []
    fetch_calls = 0

    class Response(io.BytesIO):
        headers = {}

    def flaky_feed(url, timeout):
        nonlocal fetch_calls
        fetch_calls += 1
        attempts.append((url, timeout))
        if fetch_calls < 3:
            raise OSError("temporary outage")
        return Response(b"feed")

    monkeypatch.setattr(xrs, "urlopen", flaky_feed)
    monkeypatch.setattr(xrs, "sleep", lambda seconds: attempts.append(("sleep", seconds)))
    result = xrs.fetch_swpc(timeout=2, retries=2, backoff_seconds=.25)

    assert result.body == b"feed"
    assert attempts == [
        ("https://services.swpc.noaa.gov/json/goes/primary/xrays-6-hour.json", 2),
        ("sleep", .25),
        ("https://services.swpc.noaa.gov/json/goes/primary/xrays-6-hour.json", 2),
        ("sleep", .5),
        ("https://services.swpc.noaa.gov/json/goes/primary/xrays-6-hour.json", 2),
    ]
