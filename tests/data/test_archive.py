from datetime import UTC, datetime, timedelta

import pytest

from helioguard.data.xrs import Capture, XRSError, read_archive


START = datetime(2025, 4, 7, tzinfo=UTC)


@pytest.fixture
def netcdf_capture(tmp_path):
    netcdf4 = pytest.importorskip("netCDF4")
    path = tmp_path / "goes19.nc"
    with netcdf4.Dataset(path, "w") as dataset:
        dataset.platform = "g19"
        dataset.createDimension("time", 3)
        time = dataset.createVariable("time", "i4", ("time",))
        time.units = "seconds since 2025-04-07 00:00:00 UTC"
        time[:] = [0, 60, 180]
        for band in ("xrsa", "xrsb"):
            flux = dataset.createVariable(f"{band}_flux", "f4", ("time",), fill_value=-9999)
            flux.units = "W/m2"
            flux[:] = [1e-8, -9999, 2e-8]
        flags = dataset.createVariable("xrsa_flag", "u1", ("time",), fill_value=255)
        flags.flag_masks = [3, 1, 2, 4]
        flags.flag_values = [0, 1, 2, 4]
        flags.flag_meanings = "good_data eclipse bad_data interpolated"
        flags[:] = [0, 3, 4]
    return Capture(path.name, path.read_bytes(), START + timedelta(days=30))


def test_archive_preserves_masked_flux_flags_and_assumed_availability(netcdf_capture):
    rows = read_archive(netcdf_capture, reconstruction_lag=timedelta(hours=72))
    good, bad, interpolated, unknown, *_ = rows
    assert len(rows) == 6 and good.satellite_id == "GOES-19"
    assert good.sample_at_utc == START and good.bucket_end_utc == START + timedelta(minutes=1)
    assert good.available_at_utc == good.bucket_end_utc + timedelta(hours=72)
    assert good.first_seen_at_utc == netcdf_capture.received_at_utc and good.published_at_utc is None
    assert good.availability_basis == "reconstructed" and good.raw_ref == netcdf_capture.raw_ref
    assert good.flux_w_m2 == pytest.approx(1e-8, rel=1e-6)
    assert bad.flux_w_m2 is None and bad.native_quality_code == 3
    assert bad.quality_flags == ("missing_flux", "eclipse", "bad_data")
    assert interpolated.quality_flags == ("interpolated",)
    assert unknown.band == "xrs_b" and unknown.quality_flags == ("archive_quality_unknown",)


def test_archive_rejects_invalid_file():
    pytest.importorskip("netCDF4")
    with pytest.raises(XRSError, match="Invalid GOES-R"):
        read_archive(Capture("bad.nc", b"bad file", START), reconstruction_lag=timedelta(0))
