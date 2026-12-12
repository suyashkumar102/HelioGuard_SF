"""Adapters for NOAA's SWPC minute feeds and NCEI GOES-R science files."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from math import isfinite
from time import sleep
from typing import Literal
from urllib.error import URLError
from urllib.request import urlopen

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


Band = Literal["xrs_a", "xrs_b"]
Role = Literal["primary", "secondary"]
AvailabilityBasis = Literal["observed", "reconstructed"]
MINUTE = timedelta(minutes=1)
LIVE_PRODUCT = "noaa-swpc-goes-xrs-json"
ARCHIVE_PRODUCT = "noaa-ncei-goes-r-xrsf-l2-avg1m-science"
SWPC_BASE = "https://services.swpc.noaa.gov/json/goes"
MAX_SWPC_BYTES = 16 * 1024 * 1024
ENERGY_BANDS: dict[str, Band] = {"0.05-0.4nm": "xrs_a", "0.1-0.8nm": "xrs_b"}


class XRSError(ValueError):
    """An XRS capture failed or did not match the supported source schema."""


def utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("Timestamp must include a UTC offset")
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class Capture:
    url: str
    body: bytes = field(repr=False)
    received_at_utc: datetime
    last_modified_at_utc: datetime | None = None
    sha256: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "received_at_utc", utc(self.received_at_utc))
        if self.last_modified_at_utc is not None:
            object.__setattr__(self, "last_modified_at_utc", utc(self.last_modified_at_utc))
        object.__setattr__(self, "sha256", sha256(self.body).hexdigest())

    @property
    def raw_ref(self) -> str:
        return f"sha256:{self.sha256}"


class Observation(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)

    product_id: str
    satellite_id: str
    band: Band
    sample_at_utc: AwareDatetime
    bucket_end_utc: AwareDatetime
    available_at_utc: AwareDatetime
    availability_basis: AvailabilityBasis
    revision: int = Field(default=0, ge=0)
    flux_w_m2: float | None = Field(ge=0)
    quality_flags: tuple[str, ...] = ()
    raw_ref: str
    first_seen_at_utc: AwareDatetime | None = None
    published_at_utc: AwareDatetime | None = None
    native_quality_code: int | None = None

    @field_validator("sample_at_utc", "bucket_end_utc", "available_at_utc", "first_seen_at_utc", "published_at_utc")
    @classmethod
    def to_utc(cls, value: datetime | None) -> datetime | None:
        return None if value is None else utc(value)

    @model_validator(mode="after")
    def validate_timing(self) -> "Observation":
        if self.bucket_end_utc <= self.sample_at_utc:
            raise ValueError("XRS bucket must end after its sample timestamp")
        if self.availability_basis == "observed" and self.first_seen_at_utc is not None:
            if self.available_at_utc < self.first_seen_at_utc:
                raise ValueError("Observed availability cannot precede first receipt")
        return self

    @property
    def identity(self) -> tuple[str, str, Band, datetime]:
        return self.product_id, self.satellite_id, self.band, self.sample_at_utc


def fetch_swpc(*, role: Role = "primary", warm_start: bool = False, timeout: float = 15,
               retries: int = 2, backoff_seconds: float = .5) -> Capture:
    """Fetch one bounded response with a small, deterministic retry budget."""
    if (role not in ("primary", "secondary") or not isfinite(timeout) or timeout <= 0
            or type(retries) is not int or not 0 <= retries <= 3
            or not isfinite(backoff_seconds) or backoff_seconds < 0 or backoff_seconds > 5):
        raise ValueError("A supported SWPC role and positive finite timeout are required")
    window = "7-day" if warm_start else "6-hour"
    url = f"{SWPC_BASE}/{role}/xrays-{window}.json"
    for attempt in range(retries + 1):
        try:
            with urlopen(url, timeout=timeout) as response:
                body = response.read(MAX_SWPC_BYTES + 1)
                received = datetime.now(UTC)
                modified = _last_modified(response.headers.get("Last-Modified"))
            break
        except (URLError, OSError) as error:
            if attempt == retries:
                raise XRSError(f"Could not fetch {url}: {error}") from error
            if backoff_seconds:
                sleep(backoff_seconds * (attempt + 1))
    if len(body) > MAX_SWPC_BYTES:
        raise XRSError(f"SWPC response exceeds {MAX_SWPC_BYTES} bytes")
    return Capture(url, body, received, modified)


def _last_modified(value: str | None) -> datetime | None:
    if value is not None:
        try:
            return utc(parsedate_to_datetime(value))
        except (ValueError, TypeError, OverflowError):
            pass
    return None


def _flux(value: float | int | None) -> tuple[float | None, tuple[str, ...]]:
    if value is None:
        return None, ("missing_flux",)
    if not isinstance(value, (float, int)) or isinstance(value, bool):
        raise ValueError("XRS flux must be a number or null")
    if not isfinite(value) or value < 0:
        return None, ("invalid_flux",)
    if value == 0:
        return 0.0, ("zero_flux",)
    return float(value), ()


def _sample_at(value: str | datetime) -> datetime:
    sample = utc(datetime.fromisoformat(value) if isinstance(value, str) else value)
    if sample.second or sample.microsecond:
        raise ValueError("XRS sample time must be on a UTC minute boundary")
    return sample


def read_swpc(capture: Capture) -> tuple[Observation, ...]:
    """Normalize SWPC corrected flux, using completed receipt as observed availability."""
    try:
        rows = json.loads(capture.body)
    except (ValueError, UnicodeError) as error:
        raise XRSError("SWPC response is not JSON") from error
    if not isinstance(rows, list) or not rows:
        raise XRSError("SWPC response must contain a nonempty array of rows")

    observations = []
    for index, row in enumerate(rows):
        try:
            sample = _sample_at(row["time_tag"])
            satellite = row["satellite"]
            if type(satellite) is not int or satellite <= 0:
                raise ValueError("Invalid GOES satellite number")
            band = ENERGY_BANDS[row["energy"]]
            flux, flags = _flux(row["flux"])
            # The first key is the spelling currently returned by SWPC.
            contaminated = row.get("electron_contaminaton", row.get("electron_contamination"))
            if contaminated is True:
                flags += ("electron_contamination",)
            elif contaminated is None:
                flags += ("contamination_unknown",)
            elif contaminated is not False:
                raise ValueError("Invalid SWPC electron contamination flag")
            observations.append(Observation(
                product_id=LIVE_PRODUCT,
                satellite_id=f"GOES-{satellite}",
                band=band,
                sample_at_utc=sample,
                bucket_end_utc=sample + MINUTE,
                available_at_utc=capture.received_at_utc,
                first_seen_at_utc=capture.received_at_utc,
                availability_basis="observed",
                flux_w_m2=flux,
                quality_flags=flags,
                raw_ref=capture.raw_ref,
            ))
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as error:
            raise XRSError(f"Invalid SWPC row {index}: {error}") from error
    return tuple(observations)


def _archive_values(dataset, name: str, *, raw_codes: bool = False) -> list:
    if raw_codes and name not in dataset.variables:
        return [None] * len(dataset.dimensions["time"])
    variable = dataset[name]
    if variable.dimensions != ("time",):
        raise ValueError(f"Unexpected dimensions for {name}")
    if raw_codes:
        # Preserve bits outside the advertised valid range; only the fill code is missing.
        variable.set_auto_mask(False)
        fill = getattr(variable, "_FillValue", None)
        return [None if code == fill else code for code in variable[:].tolist()]
    return variable[:].tolist()


def _archive_flag_rules(dataset, name: str) -> tuple[tuple[int, int, str], ...]:
    variable = dataset.variables.get(name)
    if variable is None or "flag_meanings" not in variable.ncattrs():
        return ()
    masks = tuple(map(int, variable.flag_masks))
    values = tuple(map(int, variable.flag_values))
    return tuple(zip(masks, values, variable.flag_meanings.split(), strict=True))


def _archive_flags(code: int | None, rules: tuple[tuple[int, int, str], ...]) -> tuple[str, ...]:
    if code is None:
        return ("archive_quality_unknown",)
    known_bits = 0
    flags = []
    for mask, value, meaning in rules:
        known_bits |= mask
        if value and code & mask == value:
            flags.append(meaning)
    if not rules or code & ~known_bits:
        flags.append("archive_quality_unknown")
    return tuple(flags)


def read_archive(capture: Capture, *, reconstruction_lag: timedelta) -> tuple[Observation, ...]:
    """Read a GOES-R avg1m file with a declared lag from bucket end for hindcasts."""
    from netCDF4 import Dataset, num2date

    if reconstruction_lag < timedelta(0):
        raise ValueError("Archive reconstruction lag cannot be negative")
    try:
        with Dataset("xrs-avg1m.nc", memory=capture.body) as dataset:
            platform = str(dataset.platform).lower()
            if platform not in {"g16", "g17", "g18", "g19"}:
                raise ValueError(f"Unsupported GOES-R platform {platform}")
            time = dataset["time"]
            samples = num2date(
                _archive_values(dataset, "time"), time.units,
                calendar=getattr(time, "calendar", "standard"), only_use_cftime_datetimes=False,
            )
            timestamps = [_sample_at(sample.replace(tzinfo=UTC)) for sample in samples]
            if not timestamps or len(set(timestamps)) != len(timestamps):
                raise ValueError("Archive must contain unique UTC minute timestamps")
            observations = []
            for stem, band in (("xrsa", "xrs_a"), ("xrsb", "xrs_b")):
                flux_name, flag_name = f"{stem}_flux", f"{stem}_flag"
                if dataset[flux_name].units != "W/m2":
                    raise ValueError(f"Unexpected units for {flux_name}")
                fluxes = _archive_values(dataset, flux_name)
                codes = _archive_values(dataset, flag_name, raw_codes=True)
                rules = _archive_flag_rules(dataset, flag_name)
                for sample, raw_flux, code in zip(timestamps, fluxes, codes, strict=True):
                    flux, flags = _flux(raw_flux)
                    bucket_end = sample + MINUTE
                    observations.append(Observation(
                        product_id=ARCHIVE_PRODUCT,
                        satellite_id=f"GOES-{platform[1:]}",
                        band=band,
                        sample_at_utc=sample,
                        bucket_end_utc=bucket_end,
                        available_at_utc=bucket_end + reconstruction_lag,
                        first_seen_at_utc=capture.received_at_utc,
                        availability_basis="reconstructed",
                        flux_w_m2=flux,
                        quality_flags=flags + _archive_flags(code, rules),
                        native_quality_code=code,
                        raw_ref=capture.raw_ref,
                    ))
    except (AttributeError, KeyError, OSError, TypeError, ValueError, OverflowError) as error:
        raise XRSError(f"Invalid GOES-R avg1m capture {capture.raw_ref}: {error}") from error
    return tuple(observations)
