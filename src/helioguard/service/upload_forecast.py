"""Run the frozen GOES-18 hindcast model on user-supplied operational files."""

from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
import re
from threading import Lock
from typing import BinaryIO, Iterable

import numpy as np

from helioguard.data.labels import HORIZON
from helioguard.data.operational_xrs import screened_bands
from helioguard.data.records import IssueContext, TARGET_ID
from helioguard.data.xrs import MINUTE
from helioguard.features.temporal import DELAY, LOOKBACK, OPERATIONAL, SPEC, minute_features, window_end
from helioguard.models.bundle import load_bundle, score_issue


MANIFEST = Path("configs/demo-model/manifest.json")
MANIFEST_SHA256 = "9253db6b7c7cdf69c06f8eb25e50bd01d58396a0de2c52df937457f5647a0cb9"
NOAA_PRODUCT = "dn_xrsf-l2-avg1m_g18"
NOAA_FILENAME = re.compile(
    rf"(?P<stem>{NOAA_PRODUCT}_(?:d(?P<day>\d{{8}})|y(?P<year>\d{{4}}))_v(?P<version>\d+-\d+-\d+))"
    r"(?: ?\(\d+\))?\.nc"
)
VARIABLES = ("xrsa_flux", "xrsb_flux", "xrsa_flag", "xrsb_flag", "electron_correction_flag")
NETCDF_LOCK = Lock()


class UploadInputError(ValueError):
    """The uploaded product cannot be scored as a GOES-18 operational capture."""


class UploadModelError(RuntimeError):
    """The pinned model failed verification or is missing."""


@dataclass(frozen=True)
class UploadedXrs:
    name: str
    digest: str
    start: datetime
    a: np.ndarray
    b: np.ndarray

    @property
    def end(self) -> datetime:
        return self.start + self.b.size * MINUTE


def _read_file(name: str, body: bytes) -> UploadedXrs:
    from netCDF4 import Dataset, num2date

    filename = NOAA_FILENAME.fullmatch(name)
    if not filename:
        raise UploadInputError("Choose an operational GOES-18 one-minute XRS .nc file from NOAA.")
    # Browsers add a numbered suffix before the extension when a download already exists.
    expected_ids = {filename["stem"] + ".nc"}
    try:
        # netCDF4/HDF5 builds are not necessarily thread-safe.
        with NETCDF_LOCK, Dataset("upload.nc", memory=body) as dataset:
            if str(dataset.platform).lower() != "g18":
                raise ValueError("Unexpected satellite")
            time = dataset["time"]
            if (time.ndim != 1 or not 0 < time.size <= 366 * 24 * 60
                    or any(dataset[key].dimensions != time.dimensions for key in VARIABLES)):
                raise ValueError("Unexpected NetCDF dimensions")
            times = time[:]
            if np.ma.is_masked(times) or not np.all(np.diff(times) == 60):
                raise ValueError("Expected consecutive minute slots within the file")
            start = num2date(times[0], time.units, calendar=getattr(time, "calendar", "standard"),
                             only_use_cftime_datetimes=False, only_use_python_datetimes=True).replace(tzinfo=UTC)
            if start.second or start.microsecond:
                raise ValueError("Expected UTC minute boundaries")
            last = start + (time.size - 1) * MINUTE
            period = filename["year"] or filename["day"]
            period_format = "%Y" if filename["year"] else "%Y%m%d"
            if start.strftime(period_format) != period or last.strftime(period_format) != period:
                raise ValueError("Observation timestamps do not match the filename date")
            if filename["year"]:
                # NOAA's annual concatenations can retain the first daily file's internal ID.
                expected_ids.add(f"{NOAA_PRODUCT}_d{start:%Y%m%d}_v{filename['version']}.nc")
            if str(dataset.id) not in expected_ids:
                raise ValueError("Unexpected internal product ID")
            # Validate both derived clocks while malformed dates can still be attributed to this file.
            end = start + (time.size + DELAY) * MINUTE
            _ = end + HORIZON
            a, b = screened_bands(dataset)
    except (AttributeError, IndexError, KeyError, OSError, OverflowError, RuntimeError, TypeError, ValueError) as error:
        raise UploadInputError(f"{name} could not be read as an operational GOES-18 one-minute XRS file.") from error
    return UploadedXrs(name, sha256(body).hexdigest(), start, a, b)


def score_upload(
    files: Iterable[tuple[str, BinaryIO]], *,
    manifest_path: Path | None = None, manifest_sha256: str | None = None,
) -> dict:
    """Score the latest hourly issue eligible by the archive's assumed arrival clock."""
    if manifest_path is None and manifest_sha256 is None:
        manifest_path, manifest_sha256 = MANIFEST, MANIFEST_SHA256
    if manifest_path is None or not manifest_sha256:
        raise UploadModelError("Configure both the upload model manifest path and its SHA-256.")
    try:
        bundle = load_bundle(manifest_path, expected_sha256=manifest_sha256)
        if (bundle.scope != "hindcast_only" or bundle.source != OPERATIONAL
                or bundle.feature_schema_id != SPEC.feature_schema_id
                or bundle.quality_policy_id != SPEC.policy.quality_policy_id
                or not set(bundle.feature_names).issubset(SPEC.feature_names)):
            raise ValueError("Incompatible GOES-18 upload model")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise UploadModelError("The pinned GOES-18 research model is missing or failed its integrity check.") from error

    uploads = [_read_file(name, stream.read()) for name, stream in files]
    latest_end = max(upload.end for upload in uploads)
    issue_at = (latest_end + DELAY * MINUTE).replace(minute=0)
    issue = IssueContext(issue_id=issue_at.isoformat(), nominal_issue_at_utc=issue_at,
                         issued_at_utc=issue_at, input_cutoff_utc=issue_at)
    end = window_end(issue)
    start = end - LOOKBACK * MINUTE
    a, b = np.full(LOOKBACK, np.nan), np.full(LOOKBACK, np.nan)
    occupied = np.zeros(LOOKBACK, dtype=bool)
    for upload in uploads:
        overlap_start, overlap_end = max(start, upload.start), min(end, upload.end)
        if overlap_end <= overlap_start:
            continue
        offset = (overlap_start - upload.start) // MINUTE
        length = (overlap_end - overlap_start) // MINUTE
        destination = (overlap_start - start) // MINUTE
        target = slice(destination, destination + length)
        previous = occupied[target]
        for band, values in ((a, upload.a), (b, upload.b)):
            incoming = values[offset:offset + length]
            if not np.array_equal(band[target][previous], incoming[previous], equal_nan=True):
                raise UploadInputError("Uploaded files disagree on overlapping minutes. Use one NOAA edition per day.")
            band[target] = incoming
        occupied[target] = True

    digest = sha256("".join(sorted({upload.digest for upload in uploads})).encode()).hexdigest()
    feature = minute_features(a, b, issue, f"upload:{digest}")
    reasons = list(feature.quality.reasons)
    score = {"probability": None, "explanation": None}
    if issue_at <= bundle.information_cutoff:
        reasons.append("bundle_vintage")
    elif feature.quality.state in bundle.supported_quality_states:
        row = feature.model_dump(mode="json")
        row["values"] = {name: feature.values[name] for name in bundle.feature_names}
        score = score_issue(row, bundle)

    valid_b = np.flatnonzero(np.isfinite(b))
    daily_b = b[-1440:]
    return {
        "target_id": TARGET_ID,
        "scope": "historical_upload",
        "source": OPERATIONAL,
        "issued_at_utc": issue_at,
        "horizon_end_utc": issue_at + HORIZON,
        "window_start_utc": start,
        "window_end_utc": end,
        "assumed_lag_minutes": DELAY,
        "model_id": bundle.bundle_id,
        "model_fit_complete_at_utc": bundle.fit_complete_at_utc,
        "manifest_sha256": manifest_sha256,
        "quality": feature.quality.state,
        "reasons": reasons,
        "coverage_72h": {"xrs_a": float(np.isfinite(a).mean()), "xrs_b": float(np.isfinite(b).mean())},
        "latest_xrs_b_at_utc": feature.quality.latest_sample_at_utc,
        "latest_xrs_b_flux": float(b[valid_b[-1]]) if valid_b.size else None,
        "peak_xrs_b_24h": float(np.nanmax(daily_b)) if np.isfinite(daily_b).any() else None,
        "files": [{"name": upload.name, "sha256": upload.digest, "start_utc": upload.start,
                   "end_utc": upload.end} for upload in uploads],
        **score,
    }
