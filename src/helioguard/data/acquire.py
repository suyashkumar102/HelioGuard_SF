"""Pin a separate official archive slice or recover exact bytes for an existing lock."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from time import sleep
from urllib.error import URLError
from urllib.request import Request, urlopen

from .xrs import Capture, _last_modified


NCEI_GOES = "https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes"
DEFAULT_CONFIG = Path("configs/data/archive-development-v1.json")
DEFAULT_ROOT = Path("data/raw/archive-development-v1")
SWPC_EVENT_ARCHIVE = "https://www.ngdc.noaa.gov/stp/space-weather/swpc-products/daily_reports/solar_event_reports"
MAX_CAPTURE_BYTES = 64 * 1024 * 1024


def fetch_capture(url: str, *, timeout: float = 40, retries: int = 2, backoff_seconds: float = .5) -> Capture:
    if timeout <= 0 or not 0 <= retries <= 3 or not 0 <= backoff_seconds <= 5:
        raise ValueError("Capture timeout, retries and backoff must be bounded and non-negative")
    request = Request(url, headers={"User-Agent": "HelioGuard-research/0.1"})
    for attempt in range(retries + 1):
        try:
            with urlopen(request, timeout=timeout) as response:
                body = response.read(MAX_CAPTURE_BYTES + 1)
                received = datetime.now(UTC)
                modified = _last_modified(response.headers.get("Last-Modified"))
            break
        except (OSError, URLError) as error:
            if attempt == retries:
                raise
            if backoff_seconds:
                sleep(backoff_seconds * (attempt + 1))
    if not body or len(body) > MAX_CAPTURE_BYTES:
        raise ValueError(f"Unexpected capture size for {url}")
    return Capture(url, body, received, modified)


def archive_sources(config: dict) -> list[dict]:
    start = datetime.fromisoformat(config["start_at_utc"]).date()
    stop = datetime.fromisoformat(config["stop_at_utc"]).date()
    if config.get("role") == "verification_only":
        if start.year != 2025 or stop.isoformat() != "2026-01-01":
            raise ValueError("Late verification is limited to the 2025 audit")
        name = f"sci_xrsf-l2-flrpt_geo_y2025_v{config['catalog_version']}.csv"
        audit = [{"file": name, "kind": "catalog", "url": (
            f"{NCEI_GOES}/multi/l2/data/xrsf-l2-flrpt_science/csv/{name}")}]
        for satellite in (18, 19):
            name = f"sci_xrsf-l2-avg1m_g{satellite}_y2025_v{config['xrs_version']}.nc"
            audit.append({"file": name, "kind": "verification_xrs", "satellite": satellite,
                          "url": f"{NCEI_GOES}/goes{satellite}/l2/data/xrsf-l2-avg1m_science/{name}"})
        return audit
    sat = int(config["satellite"])
    files = []
    if config.get("xrs_layout") == "operational_yearly":
        if stop.month != 1 or stop.day != 1:
            raise ValueError("Yearly development inputs must end before the first held-out year")
        for year in range(start.year, stop.year):
            name = f"dn_xrsf-l2-avg1m_g{sat}_y{year}_v{config['xrs_version']}.nc"
            files.append({"file": name, "kind": "operational_xrs", "year": year,
                          "url": f"{NCEI_GOES}/goes{sat}/l2/data/xrsf-l2-avg1m/{name}"})
        return files
    # Cover the full 72-hour feature window even under the longer lag assumption.
    # The trailing two days cover horizons and flares that peak after a horizon.
    day = start - timedelta(days=7)
    while day <= stop + timedelta(days=1):
        name = f"sci_xrsf-l2-avg1m_g{sat}_d{day:%Y%m%d}_v{config['xrs_version']}.nc"
        files.append({"file": name, "kind": "xrs", "date": day.isoformat(), "url": (
            f"{NCEI_GOES}/goes{sat}/l2/data/xrsf-l2-avg1m_science/{day:%Y/%m}/{name}"
        )})
        day += timedelta(days=1)
    for year in range(start.year, (stop + timedelta(days=1)).year + 1):
        name = f"sci_xrsf-l2-flrpt_geo_y{year}_v{config['catalog_version']}.csv"
        files.append({"file": name, "kind": "catalog", "year": year, "url": (
            f"{NCEI_GOES}/multi/l2/data/xrsf-l2-flrpt_science/csv/{name}"
        )})
    return files


def bulletin_sources(config: dict) -> list[dict]:
    day = datetime.fromisoformat(config["start_at_utc"]).date() - timedelta(days=config.get("history_days", 7))
    stop = datetime.fromisoformat(config["stop_at_utc"]).date()
    if config.get("xrs_layout") == "operational_yearly":
        # The preserved D+3 editions for the last three days would cross into the sealed year.
        stop -= timedelta(days=3)
    files = []
    while day < stop:
        name = f"{day:%Y%m%d}events.txt"
        files.append({"file": name, "kind": "swpc_daily_events", "date": day.isoformat(),
                      "url": f"{SWPC_EVENT_ARCHIVE}/{day:%Y/%m}/{name}"})
        day += timedelta(days=1)
    return files


def _write(path: Path, body: bytes) -> None:
    pending = path.with_suffix(path.suffix + ".tmp")
    pending.write_bytes(body)
    pending.replace(path)


def restore(rows: list[dict], root: Path) -> list[str]:
    """Restore only byte-identical inputs and retain their original receipt metadata."""
    root.mkdir(parents=True, exist_ok=True)

    def retrieve(row: dict) -> str | None:
        path = root / row["file"]
        if path.is_file() and sha256(path.read_bytes()).hexdigest() == row["sha256"]:
            return None
        try:
            capture = fetch_capture(row["url"])
        except (OSError, URLError, ValueError) as error:
            return f"{path.name}: {error}"
        if capture.sha256 != row["sha256"]:
            return f"{path.name}: upstream bytes differ from pinned SHA-256"
        _write(path, capture.body)
        return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        return [failure for failure in pool.map(retrieve, rows) if failure is not None]


def acquire_archive(config_path: Path, root: Path, *, bulletins: bool = False) -> None:
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes)
    if bulletins:
        root = root / "bulletins"
    root.mkdir(parents=True, exist_ok=True)
    lock = root / "capture-lock.json"
    published = config_path.with_suffix(".bulletins.lock.json" if bulletins else ".lock.json")
    config_hash = sha256(config_bytes).hexdigest()
    frozen = published if published.is_file() else lock
    if frozen.exists():
        lock_bytes = frozen.read_bytes()
        manifest = json.loads(lock_bytes)
        if manifest["config_sha256"] != config_hash:
            raise ValueError("Capture lock belongs to a different dataset configuration")
        failures = restore(manifest["captures"], root)
        if failures:
            raise ValueError("\n".join(failures))
        if frozen != lock:
            _write(lock, lock_bytes)
        print(f"Verified {len(manifest['captures'])} pinned source files in {lock}")
        return

    def retrieve(row: dict) -> dict:
        path = root / row["file"]
        sidecar = path.with_suffix(path.suffix + ".receipt.json")
        if path.is_file() and sidecar.is_file():
            receipt = json.loads(sidecar.read_bytes())
            if all(receipt.get(key) == value for key, value in row.items()):
                if receipt["sha256"] == sha256(path.read_bytes()).hexdigest():
                    return receipt
        for attempt in range(3):
            try:
                capture = fetch_capture(row["url"])
                break
            except OSError:
                if attempt == 2:
                    raise
        receipt = {**row, "sha256": capture.sha256, "bytes": len(capture.body),
                   "received_at_utc": capture.received_at_utc.isoformat(),
                   "last_modified_at_utc": (capture.last_modified_at_utc.isoformat()
                                            if capture.last_modified_at_utc else None)}
        _write(path, capture.body)
        _write(sidecar, json.dumps(receipt, sort_keys=True).encode())
        return receipt

    with ThreadPoolExecutor(max_workers=6) as pool:
        captures = list(pool.map(retrieve, bulletin_sources(config) if bulletins else archive_sources(config)))
    manifest = {"dataset_id": config["dataset_id"], "config_sha256": config_hash, "captures": captures}
    _write(lock, (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode())
    print(f"Pinned {len(captures)} official source files in {lock}")


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    archive = subparsers.add_parser("archive")
    archive.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    archive.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    archive.add_argument("--bulletins", action="store_true")
    old = subparsers.add_parser("recover")
    old.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    args = parser.parse_args()
    if args.action == "archive":
        acquire_archive(args.config, args.root, bulletins=args.bulletins)
    else:
        pilot = json.loads(Path("configs/data/e01-pilot.json").read_bytes())
        followup = json.loads(Path("configs/data/development-v0.json").read_bytes())
        failures = restore(pilot["captures"], args.raw_dir / "e01")
        failures.extend(restore(followup["captures"], args.raw_dir / "e01-followup"))
        if failures:
            raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
