"""Build an auditable development-only grid from separately pinned NOAA archive editions."""

from argparse import ArgumentParser
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path

from helioguard.features import FeatureSpec, build_issue_features

from .acquire import DEFAULT_CONFIG, DEFAULT_ROOT, _write, archive_sources, bulletin_sources
from .bulletins import read_daily_events
from .development import M1_FLUX_W_M2, _label_version
from .e01 import _capture, _timestamp
from .events import is_m1_plus
from .labels import HORIZON, build_outcome_label, read_noaa_composite
from .records import CoverageWindow, TARGET_ID, hourly_issues
from .snapshots import InputSnapshot
from .xrs import MINUTE, Capture, Observation, read_archive


def _json(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _manifest(root: Path, expected: list[dict], config_id: str, config_digest: str) -> tuple[bytes, list[dict]]:
    body = (root / "capture-lock.json").read_bytes()
    manifest = json.loads(body)
    rows = manifest["captures"]
    if ((manifest["dataset_id"], manifest["config_sha256"]) != (config_id, config_digest)
            or [{key: row[key] for key in matching} for row, matching in zip(rows, expected, strict=True)] != expected):
        raise ValueError("Capture lock does not match the agreed archive development grid")
    return body, rows


def _verification_reason(start, horizon, events, minute_flux, peak_support) -> str | None:
    flux = [minute_flux.get(start + step * MINUTE) for step in range(HORIZON // MINUTE + 1)]
    if None in flux:
        return "incomplete_xrs_b_horizon"
    candidates = [event for event in events if is_m1_plus(event.reported_class)]
    if candidates:
        if any(not peak_support[event.event_id] for event in candidates):
            return "catalog_peak_disagreement"
    elif max(flux) >= M1_FLUX_W_M2:
        return "strong_flux_without_new_catalog_onset"
    return None


def build_development_dataset(config_path: Path, feature_path: Path, raw_root: Path, output: Path,
                              *, replay_ledger: Path | None = None) -> dict:
    config_body = config_path.read_bytes()
    config = json.loads(config_body)
    if config["role"] != "development_only":
        raise ValueError("This exporter requires a development-only configuration")
    config_sha = sha256(config_body).hexdigest()
    spec_body = feature_path.read_bytes()
    spec = FeatureSpec.model_validate_json(spec_body)
    bulletin_root = raw_root / "bulletins"
    lock, sources = _manifest(raw_root, archive_sources(config), config["dataset_id"], config_sha)
    event_lock, bulletins = _manifest(bulletin_root, bulletin_sources(config), config["dataset_id"], config_sha)
    source_id = f"{config['dataset_id']}:{sha256(lock + event_lock).hexdigest()}"
    start, stop = _timestamp(config["start_at_utc"]), _timestamp(config["stop_at_utc"])
    lag = timedelta(minutes=config["xrs_reconstruction_lag_minutes"])
    strict_lag = timedelta(hours=config["xrs_sensitivity_lag_hours"])
    tolerance = config["verification_peak_tolerance_minutes"]

    observations: list[Observation] = []
    catalog = []
    captures: list[Capture] = []
    catalog_id = f"noaa-composite:{sha256(lock).hexdigest()}"
    for entry in sources:
        capture = _capture(raw_root, entry)
        captures.append(capture)
        if entry["kind"] == "xrs":
            observations.extend(read_archive(capture, reconstruction_lag=lag))
        else:
            catalog.extend(read_noaa_composite(capture, catalog_id=catalog_id))

    observations.sort(key=lambda row: row.sample_at_utc)
    samples = [row.sample_at_utc for row in observations]
    if len({row.identity for row in observations}) != len(observations):
        raise ValueError("Archive contains duplicate XRS minute identities")
    if {row.satellite_id for row in observations} != {f"GOES-{config['satellite']}"}:
        raise ValueError("Archive contains an unexpected satellite")

    edition_reports = [read_daily_events(_capture(bulletin_root, entry), entry["date"]) for entry in bulletins]
    history = sorted((event for edition in edition_reports for event in edition.events),
                     key=lambda event: (event.onset_at_utc, event.event_id))
    history_times = [event.onset_at_utc for event in history]
    catalog.sort(key=lambda event: event.onset_at_utc)
    catalog_times = [event.onset_at_utc for event in catalog]
    maturity = max(item.received_at_utc for item in captures)
    label_version = _label_version({"dataset_id": config["dataset_id"], "peak_tolerance_minutes": tolerance,
                                    "coverage": "all-xrs-b-minutes-and-peak-check-v1"}, captures)
    minute_flux = {row.sample_at_utc: row.flux_w_m2 for row in observations
                   if row.band == "xrs_b" and not row.quality_flags
                   and row.flux_w_m2 is not None and row.flux_w_m2 > 0}
    peak_support = {
        event.event_id: event.peak_at_utc is not None and any(
            minute_flux.get(event.peak_at_utc + offset * MINUTE, 0.0) >= M1_FLUX_W_M2
            for offset in range(-tolerance, tolerance + 1)
        )
        for event in catalog if start < event.onset_at_utc <= stop + HORIZON and is_m1_plus(event.reported_class)
    }
    longest = max(spec.policy.quality_window_minutes, *(max(f.window_minutes or 0, f.background_minutes or 0)
                                                         for f in spec.features))
    lookback = timedelta(minutes=longest + spec.window_delay_minutes)
    history_lookback = timedelta(hours=max(72, spec.quiet_lookback_hours))
    snapshot = InputSnapshot(
        snapshot_id=f"sha256:{sha256(_json({'xrs_and_history_lock': source_id, 'lag_seconds': lag.total_seconds()})).hexdigest()}",
        source_manifest_id=source_id, availability_basis="reconstructed", observations=(),
    )
    summary: Counter = Counter()
    monthly: dict[str, Counter] = defaultdict(Counter)
    verified_event_ids = set()
    catalog_event_ids = set()
    output.mkdir(parents=True, exist_ok=True)
    records = output / "issues.jsonl"
    event_file = output / "as-of-events.jsonl"
    pending = records.with_suffix(".tmp")
    rows_digest = sha256()
    probes = 0
    strict_probe_quality = Counter()
    with pending.open("wb") as stream:
        for index, issue in enumerate(hourly_issues(start, stop)):
            cutoff = issue.input_cutoff_utc
            sample_range = observations[bisect_left(samples, cutoff - lookback):bisect_left(samples, cutoff)]
            eligible = tuple(row for row in sample_range if row.bucket_end_utc <= cutoff and row.available_at_utc <= cutoff)
            issue_history = tuple(event for event in history[
                bisect_left(history_times, cutoff - history_lookback):bisect_right(history_times, cutoff)
            ] if event.available_at_utc <= cutoff)
            inputs = snapshot.model_copy(update={"observations": eligible, "events": issue_history})
            feature = build_issue_features(inputs, issue, spec)
            if index % (24 * 14) == 0:
                following = observations[bisect_left(samples, cutoff):bisect_left(samples, cutoff + 3 * MINUTE)]
                if build_issue_features(inputs.model_copy(update={"observations": eligible + tuple(following)}),
                                        issue, spec) != feature:
                    raise ValueError("A future observation changed issue-time features")
                if following:
                    probes += 1
                strict_candidates = tuple(row.model_copy(update={"available_at_utc": row.bucket_end_utc + strict_lag})
                                          for row in sample_range
                                          if row.bucket_end_utc + strict_lag <= cutoff)
                strict = inputs.model_copy(update={"observations": strict_candidates})
                strict_probe_quality[build_issue_features(strict, issue, spec).quality.state] += 1

            horizon = issue.issued_at_utc + HORIZON
            in_window = catalog[
                bisect_right(catalog_times, issue.issued_at_utc):bisect_right(catalog_times, horizon)
            ]
            reason = _verification_reason(issue.issued_at_utc, horizon, in_window, minute_flux, peak_support)
            coverage = CoverageWindow(catalog_id=catalog_id, start_at_utc=issue.issued_at_utc,
                                      end_at_utc=horizon, available_at_utc=maturity,
                                      state="unknown" if reason else "verified")
            label = build_outcome_label(issue, in_window, label_version=label_version, coverage=coverage, as_of=maturity)
            if reason is not None:
                label = label.model_copy(update={"reason": reason})
            for counts in (summary, monthly[cutoff.strftime("%Y-%m")]):
                counts["issues"] += 1
                counts[f"feature_{feature.quality.state}"] += 1
                counts[f"label_{label.state}"] += 1
                if label.y is not None:
                    counts[f"verified_y{label.y}"] += 1
                if label.event_ids:
                    counts["catalog_positive_issue_hours"] += 1
                if issue_history:
                    counts["issues_with_visible_edited_events"] += 1
                if reason is not None:
                    counts[reason] += 1
            catalog_event_ids.update(label.event_ids)
            if label.y == 1:
                verified_event_ids.update(label.event_ids)

            body = _json({
                "issue_id": issue.issue_id, "issue": issue.model_dump(mode="json"),
                "features": feature.model_dump(mode="json"), "label": label.model_dump(mode="json"),
                "event_history": {
                    "event_history_coverage": "unknown", "availability_basis": "reconstructed",
                    "start_at_utc": (cutoff - history_lookback).isoformat(),
                    "last_visible_at_utc": max((row.available_at_utc.isoformat() for row in issue_history), default=None),
                    "event_ids": [row.event_id for row in issue_history],
                },
                "last_input_available_at_utc": max((row.available_at_utc for row in eligible),
                                                    default=None).isoformat() if eligible else None,
                "verification_coverage": coverage.model_dump(mode="json"),
            })
            stream.write(body)
            rows_digest.update(body)
    pending.replace(records)
    _write(event_file, b"".join(_json(event.model_dump(mode="json")) for event in history))
    report = {
        "dataset_id": config["dataset_id"], "role": "development_only", "target_id": TARGET_ID,
        "range": [start.isoformat(), stop.isoformat()], "config_sha256": config_sha,
        "xrs_catalog_lock_sha256": sha256(lock).hexdigest(), "bulletin_lock_sha256": sha256(event_lock).hexdigest(),
        "feature_spec_sha256": sha256(spec_body).hexdigest(), "snapshot_id": snapshot.snapshot_id,
        "label_version": label_version, "label_maturity_utc": maturity.isoformat(),
        "issues_sha256": rows_digest.hexdigest(), "as_of_events_sha256": sha256(event_file.read_bytes()).hexdigest(),
        "counts": dict(summary), "monthly_counts": {month: dict(counts) for month, counts in monthly.items()},
        "catalog_distinct_events": len(catalog_event_ids), "verified_distinct_events": len(verified_event_ids),
        "as_of_edited_events": len(history), "skipped_xra_reports": sum(item.skipped_xra_reports for item in edition_reports),
        "raw_observation_rows": len(observations), "clean_xrs_b_minutes_with_padding": len(minute_flux),
        "xrs_availability": "reconstructed_science_product_lag_proxy",
        "xrs_archive_latest_modified_at_utc": max(
            (entry["last_modified_at_utc"] or "") for entry in sources if entry["kind"] == "xrs"
        ),
        "strict_lag_hours": config["xrs_sensitivity_lag_hours"], "strict_quality_probes": dict(strict_probe_quality),
        "future_prefix_probes_passed": probes, "fit_ready": False,
        "fitting_blockers": [
            "original_issue_time_xrs_vintage_unverified", "catalog_labels_mature_after_development_range",
            "archived_edited_event_history_incomplete_for_quiet_or_persistence",
        ],
        "verified_labels_mature_by_development_end": summary["label_verified"] if maturity < stop else 0,
    }
    _write(output / "report.json", (json.dumps(report, sort_keys=True, indent=2) + "\n").encode())
    if replay_ledger is not None:
        from contextlib import closing
        from helioguard.service.storage import Ledger

        with closing(Ledger(replay_ledger)) as ledger:
            ledger.put_observations(config["dataset_id"], observations)
            ledger.register_run(config["dataset_id"], TARGET_ID, "archive")
    return report


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--features", type=Path, default=Path("configs/data/feature-v0.json"))
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--output", type=Path, default=Path("experiments/outputs/archive-development-v1"))
    parser.add_argument("--replay-ledger", type=Path)
    args = parser.parse_args()
    report = build_development_dataset(args.config, args.features, args.root, args.output, replay_ledger=args.replay_ledger)
    print(json.dumps({key: report[key] for key in ("dataset_id", "counts", "verified_distinct_events",
                                                   "verified_labels_mature_by_development_end", "fit_ready",
                                                   "issues_sha256")}, indent=2))


if __name__ == "__main__":
    main()
