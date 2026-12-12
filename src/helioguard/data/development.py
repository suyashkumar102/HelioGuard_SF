"""Export the bounded HG-D03/D04/D05 development handoff from frozen GOES captures."""

import argparse
from collections import Counter
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path

from helioguard.features import FeatureSpec, build_issue_features

from .e01 import _capture, _timestamp, run_pilot
from .events import is_m1_plus, merge_event_history, read_edited_events
from .labels import CatalogEvent, HORIZON, build_outcome_label, read_noaa_composite
from .records import CoverageWindow, IssueContext, hourly_issues
from .scenarios import Scenario, apply_scenario
from .snapshots import InputSnapshot, build_snapshot
from .xrs import Capture, MINUTE, read_archive, read_swpc


M1_FLUX_W_M2 = 1e-5


def _encode(value) -> bytes:
    return (json.dumps(value, indent=2, allow_nan=False) + "\n").encode()


def _archive_verification(sources: list[Capture]) -> tuple[str, dict[datetime, float]]:
    satellites = set()
    slots: dict[datetime, float] = {}
    for capture in sources:
        for row in read_archive(capture, reconstruction_lag=timedelta()):
            satellites.add(row.satellite_id)
            if row.band == "xrs_b" and not row.quality_flags and row.flux_w_m2 is not None and row.flux_w_m2 > 0:
                if row.sample_at_utc in slots:
                    raise ValueError("Archive verification requires unique XRS-B minute slots")
                slots[row.sample_at_utc] = row.flux_w_m2
    if len(satellites) != 1:
        raise ValueError("Archive verification requires a single satellite")
    return satellites.pop(), slots


def _independent_peak(event: CatalogEvent, slots: dict[datetime, float], satellite: str, tolerance: int) -> float | None:
    if event.source_satellite in (None, satellite) or event.peak_at_utc is None:
        return None
    nearby = (slots.get(event.peak_at_utc + offset * MINUTE, 0.0) for offset in range(-tolerance, tolerance + 1))
    return max(nearby) or None


def _label_version(design: dict, sources: list[Capture]) -> str:
    provenance = {"design": design, "sources": [{"sha256": source.sha256, "receipt_utc": source.received_at_utc.isoformat()}
                                               for source in sources]}
    return f"noaa-onset-development-v1:{sha256(_encode(provenance)).hexdigest()}"


def _label_rows(pilot_manifest, config, captures):
    quiet = config["quiet_verification"]
    active = config["active_verification"]
    active_window = active["label_window"]
    by_window = {}
    for window in [*pilot_manifest["label_windows"], active_window]:
        capture = captures[window["catalog"]]
        catalog_id = f"noaa-composite-v1-0-1:{capture.sha256}"
        events = read_noaa_composite(capture, catalog_id=catalog_id)
        start, stop = _timestamp(window["start"]), _timestamp(window["end"])
        candidates = [event for event in events if start < event.onset_at_utc <= stop + HORIZON and is_m1_plus(event.reported_class)]
        policy = active if window == active_window else quiet if window["name"] == quiet["label_window"] else None
        sources = [captures[name] for name in policy["source_files"]] if policy else []
        available = max(source.received_at_utc for source in (capture, *sources))
        version = _label_version({"window": window, "verification": policy}, [capture, *sources])
        archive_satellite, slots = _archive_verification(sources) if sources else (None, {})
        peaks = {}
        if policy is active:
            for event in candidates:
                peaks[event.event_id] = _independent_peak(event, slots, archive_satellite, active["peak_match_tolerance_minutes"])

        issues = hourly_issues(start, stop)
        labels = []
        for issue in issues:
            actual = issue.issued_at_utc
            horizon = actual + HORIZON
            fluxes = [slots.get(actual + step * MINUTE) for step in range(HORIZON // MINUTE + 1)] if policy else []
            complete = bool(fluxes) and None not in fluxes
            verified = False
            if complete and policy is quiet:
                verified = all(flux < M1_FLUX_W_M2 for flux in fluxes)
            elif complete and policy is active:
                in_window = [event for event in candidates if actual < event.onset_at_utc <= horizon]
                verified = bool(in_window) and all((peaks[event.event_id] or 0) >= M1_FLUX_W_M2 for event in in_window)
            coverage = CoverageWindow(catalog_id=catalog_id, start_at_utc=actual, end_at_utc=horizon,
                                      available_at_utc=available, state="verified" if verified else "unknown")
            label = build_outcome_label(issue, events, label_version=version, coverage=coverage, as_of=available)
            if verified and policy is quiet and label.event_ids:
                raise ValueError("The pinned NOAA catalog and quiet irradiance evidence disagree")
            labels.append(label)

        group = {
            "counts": dict(Counter(label.state for label in labels)),
            "verified_positive_hours": sum(label.y == 1 for label in labels),
            "verified_negative_hours": sum(label.y == 0 for label in labels),
            "issue_hours_with_known_positive_event": sum(bool(label.event_ids) for label in labels),
            "records": [{"issue": issue.model_dump(mode="json"), "label": label.model_dump(mode="json")}
                        for issue, label in zip(issues, labels, strict=True)],
        }
        if policy is active:
            group["independent_peak_audit"] = {
                "satellite": archive_satellite, "valid_xrs_b_minutes": len(slots),
                "qualifying_catalog_events": len(candidates),
                "corroborated_events": sum((peak or 0) >= M1_FLUX_W_M2 for peak in peaks.values()),
                "unmatched": [{"event_id": event.event_id, "class": event.reported_class,
                               "catalog_satellite": event.source_satellite, "peak_w_m2": peaks[event.event_id]}
                              for event in candidates if (peaks[event.event_id] or 0) < M1_FLUX_W_M2],
            }
        by_window[window["name"]] = group
    return by_window


def _archive_series(captures, names, lag):
    return tuple(row for name in names for row in read_archive(captures[name], reconstruction_lag=lag))


def _robustness(config, captures, pilot_manifest, spec):
    lag = timedelta(minutes=config["archive_proxy_lag_minutes"])
    source_id = f"{config['capture_batch_id']}/archive-proxy-{config['archive_proxy_lag_minutes']}m"
    baseline = build_snapshot(_archive_series(captures, config["archive_primary"], lag), source_manifest_id=source_id)
    donor = _archive_series(captures, config["archive_switch_donor"], lag)
    grid = config["robustness_grid"]
    issues = hourly_issues(_timestamp(grid["start"]), _timestamp(grid["stop"]))
    control = [build_issue_features(baseline, issue, spec) for issue in issues]
    strict_lag = timedelta(hours=pilot_manifest["archive_reconstruction_lag_hours"])
    strict = build_snapshot(_archive_series(captures, config["archive_primary"], strict_lag),
                            source_manifest_id=f"{config['capture_batch_id']}/archive-file-lag")
    strict_rows = [build_issue_features(strict, issue, spec) for issue in issues]
    scenarios = {}
    for definition in config["scenarios"]:
        scenario = Scenario.model_validate(definition)
        sample = apply_scenario(baseline, scenario, donor=donor)
        rows = [build_issue_features(sample, issue, spec) for issue in issues]
        comparisons = list(zip(issues, control, rows, strict=True))
        scenarios[scenario.name] = {
            "snapshot_id": sample.snapshot_id,
            "affected_issues": sum(original.values != row.values or original.quality != row.quality
                                   for _, original, row in comparisons),
            "changed_feature_values": sum(original.values != row.values for _, original, row in comparisons),
            "changed_quality_state": sum(original.quality.state != row.quality.state for _, original, row in comparisons),
            "unavailable_hours": [issue.issued_at_utc.isoformat() for issue, _, row in comparisons
                                  if row.quality.state == "unavailable"],
            "first_available_after_perturbation": next((issue.issued_at_utc.isoformat() for issue, _, row in comparisons
                                                        if issue.issued_at_utc >= scenario.end_at_utc
                                                        and row.quality.state != "unavailable"), None),
            "records": [row.model_dump(mode="json") for row in rows],
        }
    return {"archive_proxy_lag_minutes": config["archive_proxy_lag_minutes"], "archive_file_lag_hours": strict_lag / timedelta(hours=1),
            "control_snapshot_id": baseline.snapshot_id, "file_lag_snapshot_id": strict.snapshot_id,
            "control_quality_counts": dict(Counter(row.quality.state for row in control)),
            "file_lag_quality_counts": dict(Counter(row.quality.state for row in strict_rows)),
            "control_records": [row.model_dump(mode="json") for row in control], "scenarios": scenarios}


def build_report(pilot_manifest, config, spec, e01_root, followup_root):
    captures = {entry["file"]: _capture(e01_root, entry) for entry in pilot_manifest["captures"]}
    captures.update({entry["file"]: _capture(followup_root, entry) for entry in config["captures"]})
    probe = captures[pilot_manifest["primary_sequence"][-1]].received_at_utc
    nominal = probe.replace(minute=0, second=0, microsecond=0)
    issue = IssueContext(issue_id="e02-pilot-probe", nominal_issue_at_utc=nominal, issued_at_utc=probe, input_cutoff_utc=probe)
    observations = tuple(row for name in pilot_manifest["primary_sequence"] for row in read_swpc(captures[name]))
    event_reads = [read_edited_events(captures[name]) for name in pilot_manifest["edited_event_captures"] + config["edited_event_followup"]]
    history = merge_event_history(event for rows in event_reads for event in rows)
    live = build_snapshot(observations, source_manifest_id=pilot_manifest["manifest_id"], events=history)
    feature = build_issue_features(live, issue, spec)
    replay = InputSnapshot.model_validate_json(live.model_dump_json())
    prefix = build_snapshot(observations, source_manifest_id=pilot_manifest["manifest_id"],
                            events=(event for event in history if event.available_at_utc <= probe))
    if build_issue_features(replay, issue, spec) != feature:
        raise ValueError("Live and replay feature rows differ for the same snapshot")
    if build_issue_features(prefix, issue, spec).model_dump(exclude={"snapshot_id"}) != feature.model_dump(exclude={"snapshot_id"}):
        raise ValueError("Event receipts after the cutoff changed pre-cutoff features")

    pilot = run_pilot(pilot_manifest, e01_root)
    label_rows = _label_rows(pilot_manifest, config, captures)
    followup_names = config["edited_event_followup"]
    return {
        "schema_version": "0", "feature_names": spec.feature_names,
        "labels_sha256": sha256(_encode(label_rows)).hexdigest(), "labels": label_rows,
        "noaa_vs_suryabench": pilot["labels"],
        "natural_archive_coverage": pilot["archive"],
        "event_history": {"catalog": "noaa-swpc-edited-events", "captured_editions": len(event_reads),
                          "followup_identical_bytes": len({captures[name].sha256 for name in followup_names}) == 1,
                          "first_seen_identities": len({event.identity for event in history}),
                          "changed_observed_revisions": sum(event.revision > 0 for event in history),
                          "coverage": "unknown", "quiet_candidate_hours": config["quiet_candidate_hours"]},
        "observed_probe": {"kind": "pilot_probe", "issue": issue.model_dump(mode="json"), "forecast_issued": False,
                           "live_replay_equal": True, "future_event_prefix_equal": True, "row": feature.model_dump(mode="json")},
        "robustness": _robustness(config, captures, pilot_manifest, spec),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-dir", type=Path, default=Path("configs/data"))
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--output", type=Path, default=Path("experiments/outputs/goes-development-v0.json"))
    args = parser.parse_args()
    manifests = {name: (args.config_dir / name).read_bytes()
                 for name in ("e01-pilot.json", "development-v0.json", "feature-v0.json")}
    report = build_report(json.loads(manifests["e01-pilot.json"]), json.loads(manifests["development-v0.json"]),
                          FeatureSpec.model_validate_json(manifests["feature-v0.json"]),
                          args.raw_dir / "e01", args.raw_dir / "e01-followup")
    report["configuration_sha256"] = {name: sha256(body).hexdigest() for name, body in manifests.items()}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(_encode(report))
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
