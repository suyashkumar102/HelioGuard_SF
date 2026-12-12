"""Build the development-only GOES-18 / preserved SWPC edition hindcast grid."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path

from netCDF4 import Dataset, num2date
import numpy as np

from helioguard.evaluation.splits import TimeBlock, build_manifest, utc_text
from helioguard.features.temporal import SPEC, DELAY, LOOKBACK, OPERATIONAL, minute_features, window_end

from .acquire import _write, archive_sources, bulletin_sources
from .archive_development import _json, _manifest
from .bulletins import read_daily_events
from .e01 import _capture
from .events import is_m1_plus
from .labels import CatalogEvent, HORIZON, OutcomeLabel, build_outcome_label
from .records import CoverageWindow, TARGET_ID, hourly_issues
from .xrs import MINUTE, Observation

RAW = Path("data/raw/phase3")
DATA_CONFIG = Path("configs/data/operational-editions-v1.json")
PROTOCOL = Path("configs/science/phase3-v1.json")
OUTPUT = Path("experiments/outputs/phase3-v1")
CATALOG = "swpc-archived-xra-edition-v1"
DAY = timedelta(days=1)


def midnight(value: date) -> datetime:
    return datetime.combine(value, datetime.min.time(), tzinfo=UTC)


def read_protocol():
    protocol = json.loads(PROTOCOL.read_bytes())
    blocks = {key: TimeBlock(*(midnight(date.fromisoformat(value)) for value in pair))
              for key, pair in protocol["roles"].items()}
    if (protocol["target_id"] != TARGET_ID or blocks["final_test"].start != datetime(2026, 1, 1, tzinfo=UTC)
            or blocks["audit"].end > blocks["final_test"].start
            or protocol["embargo_hours_after_horizon"] < 73):
        raise ValueError("Protocol changes require a new reviewed development version")
    return protocol, blocks


@dataclass
class MinuteTape:
    start: datetime
    a: np.ndarray
    b: np.ndarray
    snapshot_id: str
    references: dict[int, str]

    def window(self, issue):
        start = window_end(issue) - LOOKBACK * MINUTE
        offset = (start - self.start) // MINUTE
        if offset < 0 or offset + LOOKBACK > len(self.b):
            raise ValueError("Issue lies outside the pinned XRS grid")
        return self.a[offset:offset + LOOKBACK], self.b[offset:offset + LOOKBACK]

    def observations(self, start, stop):
        """Reconstitute the same quality-screened slots for replay and parity tests."""
        if start < self.start or stop > self.start + len(self.b) * MINUTE:
            raise ValueError("Replay outside the pinned grid")
        for offset in range((start - self.start) // MINUTE, (stop - self.start) // MINUTE):
            sample = self.start + offset * MINUTE
            for band, series in (("xrs_a", self.a), ("xrs_b", self.b)):
                value = series[offset]
                valid = np.isfinite(value)
                yield Observation(product_id=OPERATIONAL[0], satellite_id=OPERATIONAL[1], band=band,
                                  sample_at_utc=sample, bucket_end_utc=sample + MINUTE,
                                  available_at_utc=sample + (1 + DELAY) * MINUTE,
                                  availability_basis="reconstructed", revision=0,
                                  flux_w_m2=float(value) if valid else None,
                                  quality_flags=() if valid else ("archive_unusable",),
                                  raw_ref=self.references[sample.year])


def checked_sources(*, bulletins=False):
    config_bytes = DATA_CONFIG.read_bytes()
    config = json.loads(config_bytes)
    _, blocks = read_protocol()
    if datetime.fromisoformat(config["stop_at_utc"]) != blocks["final_test"].start:
        raise ValueError("Archive must stop at the sealed year")
    root = RAW / "bulletins" if bulletins else RAW
    sources = bulletin_sources(config) if bulletins else archive_sources(config)
    body, files = _manifest(root, sources, config["dataset_id"], sha256(config_bytes).hexdigest())
    suffix = ".bulletins.lock.json" if bulletins else ".lock.json"
    if body != DATA_CONFIG.with_suffix(suffix).read_bytes():
        raise ValueError("Local source lock differs from the published lock")
    return root, files, sha256(body).hexdigest()


def read_tape() -> MinuteTape:
    root, files, digest = checked_sources()
    references = {}
    arrays = {"xrsa": [], "xrsb": []}
    start = None
    previous = None
    for row in files:
        capture = _capture(root, row)
        references[row["year"]] = capture.raw_ref
        with Dataset("goes.nc", memory=capture.body) as data:
            time = data["time"]
            if data.platform.lower() != "g18" or not np.all(np.diff(time[:]) == 60):
                raise ValueError("Expected consecutive GOES-18 minute slots")
            begin, last = [value.replace(tzinfo=UTC) for value in num2date(
                time[[0, -1]], time.units, only_use_cftime_datetimes=False)]
            if (begin.year != row["year"] or last.year != row["year"] or begin.second or begin.microsecond
                    or (previous and begin != previous + MINUTE)):
                raise ValueError("XRS files overlap or leave an unmarked gap")
            previous = last
            start = start or begin
            electron = data["electron_correction_flag"][:].filled(65535)
            for band, significant in (("xrsa", 8), ("xrsb", 16)):
                variable = data[band + "_flux"]
                if variable.units != "W/m2":
                    raise ValueError("Unexpected irradiance units")
                flux = variable[:].filled(np.nan).astype(np.float64)
                # Exclude bad, eclipse and interpolated minutes, invalid/decaying
                # electron correction and significant contamination in this band.
                mask = (data[band + "_flag"][:].filled(255) == 0) & ((electron & (7 | significant)) == 0)
                arrays[band].append(np.where(mask & np.isfinite(flux) & (flux > 0), flux, np.nan))
    return MinuteTape(start, np.concatenate(arrays["xrsa"]), np.concatenate(arrays["xrsb"]),
                      f"goes18-op-lag{DELAY}:{digest}", references)


@dataclass(frozen=True)
class Edition:
    available: datetime
    events: tuple[CatalogEvent, ...]
    usable: bool


def read_editions():
    root, files, digest = checked_sources(bulletins=True)
    editions = {}
    for row in files:
        capture = _capture(root, row)
        day = date.fromisoformat(row["date"])
        report = read_daily_events(capture, row["date"], separate_onsets=True)
        available = max(report.available_at_utc, midnight(day) + 4 * DAY)
        # A report fixes only its own XRA endpoint. It cannot establish the
        # later reconciled class, or supply recent-event predictors before release.
        usable = (capture.last_modified_at_utc is not None and report.available_at_utc >= midnight(day) + 3 * DAY
                  and report.skipped_xra_reports == 0 and bool(report.events)
                  and sum(b" XRA " in line for line in capture.body.splitlines()) == len(report.events))
        events = {}
        for row_event in report.events:
            if row_event.peak_at_utc is None or row_event.end_at_utc is None:
                usable = False
            stamp = row_event.onset_at_utc
            if stamp in events:
                if is_m1_plus(row_event.reported_class) != is_m1_plus(events[stamp].reported_class):
                    usable = False
                continue
            fields = row_event.model_dump()
            fields.update(catalog_id=CATALOG, event_id=f"XRA-{stamp:%Y%m%d%H%M}",
                          activity_state="settled", available_at_utc=available)
            events[stamp] = CatalogEvent(**fields)
        editions[day] = Edition(available, tuple(events.values()), usable)
    return editions, f"{CATALOG}:{digest}"


def label_for(issue, editions, version, as_of):
    start = issue.issued_at_utc
    horizon = start + HORIZON
    pair = [editions.get(day) for day in (start.date(), horizon.date())]
    if any(item is None or not item.usable for item in pair):
        return OutcomeLabel(issue_id=issue.issue_id, target_id=TARGET_ID, label_version=version,
                            horizon_end_utc=horizon, state="unverifiable", reason="incomplete_edition")
    coverage = CoverageWindow(catalog_id=CATALOG, start_at_utc=start, end_at_utc=horizon,
                              available_at_utc=max(item.available for item in pair), state="verified")
    return build_outcome_label(issue, (event for item in pair for event in item.events),
                               label_version=version, coverage=coverage, as_of=as_of)


def released_history(issued, editions):
    """A fixed D-4 through D-30 daily history, excluding unavailable editions."""
    active = []
    for offset in range(4, 31):
        edition = editions.get(issued.date() - offset * DAY)
        if edition is None or not edition.usable or edition.available > issued:
            active.append(None)
        else:
            active.append(sum(is_m1_plus(event.reported_class) is True for event in edition.events))
    return active


def quiet_proxy(values, hours):
    window = values[-hours * 60:]
    if np.any(window >= 1e-5):
        return False
    return True if np.all(np.isfinite(window)) else None


def prepare(output: Path = OUTPUT):
    protocol, blocks = read_protocol()
    tape = read_tape()
    editions, version = read_editions()
    stop = blocks["final_test"].start
    issues = hourly_issues(blocks["train"].start, stop)
    output.mkdir(parents=True, exist_ok=True)
    issue_file = output / "issues.jsonl"
    tmp = issue_file.with_suffix(".tmp")
    labels, meta = {}, []
    stats = Counter()
    label_hash = sha256()
    issue_hash = sha256()
    with tmp.open("wb") as stream:
        for issue in issues:
            a, b = tape.window(issue)
            feature = minute_features(a, b, issue, tape.snapshot_id)
            label = label_for(issue, editions, version, stop)
            labels[issue.issue_id] = label.model_dump(mode="json")
            label_hash.update(_json(labels[issue.issue_id]))
            meta.append(issue.model_dump(mode="json"))
            stats[feature.quality.state] += 1
            stats[label.state] += 1
            body = _json({
                "issue": meta[-1], "feature": feature.model_dump(mode="json"), "label": labels[issue.issue_id],
                "available_through_utc": utc_text(window_end(issue)),
                "strong_onsets_by_released_day": released_history(issue.input_cutoff_utc, editions),
                "flux_quiet": {str(h): quiet_proxy(b, h) for h in protocol["quiet_hours"]},
                "coverage_72h": float(np.isfinite(b).mean()),
            })
            issue_hash.update(body)
            stream.write(body)
    # Enumerate final-test IDs from the calendar only. No test outcomes or samples are read.
    final = hourly_issues(stop, blocks["final_test"].end)
    meta.extend(item.model_dump(mode="json") for item in final)
    provenance = dict(snapshot_id=tape.snapshot_id, feature_schema_id=SPEC.feature_schema_id,
                      snapshot_sha256=tape.snapshot_id.split(":")[1], label_version=version,
                      label_sha256=label_hash.hexdigest())
    split = build_manifest(meta, labels, blocks, provenance, embargo_hours=protocol["embargo_hours_after_horizon"])
    days = {day.isoformat(): dict(available_at_utc=utc_text(edition.available), usable=edition.usable,
                                 events=[event.model_dump(mode="json") for event in edition.events])
            for day, edition in editions.items()}
    edition_body = _json(days)
    _write(output / "editions.json", edition_body)
    _write(output / "split.json", _json(split.to_dict()))
    tmp.replace(issue_file)
    metadata = {
        "schema_version": "0", "protocol_sha256": sha256(PROTOCOL.read_bytes()).hexdigest(),
        "feature_sha256": sha256(SPEC.model_dump_json().encode()).hexdigest(),
        "split_id": split.split_id, "inputs": provenance, "counts": dict(stats),
        "issues_sha256": issue_hash.hexdigest(), "editions_sha256": sha256(edition_body).hexdigest(),
        "total_editions": len(days), "usable_editions": sum(item.usable for item in editions.values()),
        "suitable_for_live": False, "issue_count": len(issues), "sealed_final_issue_count": len(final),
    }
    _write(output / "dataset.json", _json(metadata))
    return metadata


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    print(json.dumps(prepare(parser.parse_args().output), indent=2))
