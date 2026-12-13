from datetime import UTC, datetime

import pytest


@pytest.mark.parametrize(("name", "source_id", "accepted"), [
    ("d20250101", "d20250101", True),
    ("y2025", "d20250101", True),
    ("y2025", "y2025", True),
    ("y2024", "d20250101", False),
    ("d20250102", "d20250101", False),
])
def test_uploaded_archive_period_matches_its_contents(tmp_path, name, source_id, accepted):
    netcdf4 = pytest.importorskip("netCDF4")
    from helioguard.service.upload_forecast import UploadInputError, _read_file

    def archive_name(period):
        return f"dn_xrsf-l2-avg1m_g18_{period}_v2-2-2.nc"

    path = tmp_path / "upload.nc"
    with netcdf4.Dataset(path, "w") as dataset:
        dataset.platform = "g18"
        dataset.id = archive_name(source_id)
        dataset.createDimension("time", 2)
        time = dataset.createVariable("time", "i4", ("time",))
        time.units = "seconds since 2025-01-01 00:00:00 UTC"
        time[:] = [0, 60]
        dataset.createVariable("electron_correction_flag", "u2", ("time",))[:] = 0
        for band in ("xrsa", "xrsb"):
            flux = dataset.createVariable(f"{band}_flux", "f4", ("time",))
            flux.units = "W/m2"
            flux[:] = 1e-6
            dataset.createVariable(f"{band}_flag", "u1", ("time",))[:] = 0
    filename = archive_name(name).removesuffix(".nc") + " (1).nc"
    if not accepted:
        with pytest.raises(UploadInputError):
            _read_file(filename, path.read_bytes())
        return
    assert _read_file(filename, path.read_bytes()).start == datetime(2025, 1, 1, tzinfo=UTC)
