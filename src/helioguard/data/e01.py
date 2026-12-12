"""Reproduce the E01 pilot report from pinned local captures, without network access."""

import argparse
from bisect import bisect_right
from collections import Counter
import csv
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from itertools import pairwise
import json
from pathlib import Path
import re
from statistics import median

from .events import is_m1_plus
from .snapshots import build_snapshot, measure_coverage
from .xrs import Capture, read_archive, read_swpc


def _timestamp(value: str) -> datetime:
    # The named NOAA and SuryaBench CSV time fields use UTC without an offset.
    time = datetime.fromisoformat(value)
    return time.replace(tzinfo=UTC) if time.tzinfo is None else time.astimezone(UTC)


def _capture(root, entry):
    capture = Capture(
        entry["url"], (root / entry["file"]).read_bytes(), _timestamp(entry["received_at_utc"]),
        _timestamp(entry["last_modified_at_utc"]) if entry.get("last_modified_at_utc") else None,
    )
    if capture.sha256 != entry["sha256"] or len(capture.body) != entry["bytes"]:
        raise ValueError(f"Capture does not match manifest: {entry['file']}")
    return capture


def _coverage(rows, start, end):
    return {band: asdict(value) for band, value in measure_coverage(rows, start=start, end=end).items()}


def _summary(values):
    return {"count": len(values), "min": min(values), "median": median(values), "max": max(values)} if values else {
        "count": 0, "min": None, "median": None, "max": None,
    }


def _compare_flux(left_rows, right_rows):
    left = {(row.band, row.sample_at_utc): row for row in left_rows}
    matches = []
    for row in right_rows:
        peer = left.get((row.band, row.sample_at_utc))
        if peer is not None:
            matches.append((peer, row))
    result = {}
    for band in ("xrs_a", "xrs_b"):
        matching = [(left, right) for left, right in matches if left.band == band]
        positive = [(left, right) for left, right in matching if (left.flux_w_m2 or 0) > 0 and (right.flux_w_m2 or 0) > 0]
        result[band] = {
            "matching_minutes": len(matching),
            "positive_pairs": len(positive),
            "unflagged_positive_pairs": sum(not left.quality_flags and not right.quality_flags for left, right in positive),
            "right_over_left_ratio": _summary([right.flux_w_m2 / left.flux_w_m2 for left, right in positive]),
        }
    return result


def _csv(body):
    return csv.DictReader(body.decode("utf-8-sig").splitlines())


def _label_comparison(benchmark, catalog, start, end):
    # Count the composite product's distinct candidate rows by native event ID and onset.
    events = sorted({(_timestamp(row["start_time"]), row["flare_id"], row["flare_class"])
                     for row in catalog if row["start_time"] and is_m1_plus(row["flare_class"])})
    onsets = [event[0] for event in events]
    counts = Counter({"both_positive": 0, "noaa_only": 0, "surya_only": 0, "both_negative": 0})
    mismatches = []
    right_edge_changes = 0
    for row in benchmark:
        issue = _timestamp(row["timestamp"])
        if not start <= issue < end:
            continue
        horizon = issue + timedelta(hours=24)
        candidates = events[bisect_right(onsets, issue):bisect_right(onsets, horizon)]
        noaa_positive, surya_positive = bool(candidates), row["label_max"] == "1"
        right_edge_changes += noaa_positive and all(event[0] == horizon for event in candidates)
        counts[("both_negative", "surya_only", "noaa_only", "both_positive")[2 * noaa_positive + surya_positive]] += 1
        if noaa_positive != surya_positive:
            mismatches.append({
                "issue_utc": issue.isoformat(), "surya_max_class": row["max_goes_class"],
                "noaa_events": [{"onset_utc": onset.isoformat(), "id": event_id, "class": flare_class}
                                for onset, event_id, flare_class in candidates],
            })
    return {"common_issue_hours": sum(counts.values()), "counts": dict(counts),
            "right_edge_changes": right_edge_changes, "mismatches": mismatches}


def _edited_rows(capture):
    return {(row["begin_datetime"], row["observatory"], row["bin"]): row
            for row in json.loads(capture.body) if row["type"] == "XRA"}


def _edited_comparison(earlier, later):
    old, new = _edited_rows(earlier), _edited_rows(later)
    added = new.keys() - old.keys()
    ended_lags = [(later.received_at_utc - _timestamp(new[key]["end_datetime"])).total_seconds()
                  for key in added if new[key]["end_datetime"]]
    return {
        "rows_in_earlier": len(old), "rows_in_later": len(new), "new_rows": len(added),
        "changed_end": sum(old[key]["end_datetime"] != new[key]["end_datetime"] for key in old.keys() & new.keys()),
        "changed_class": sum(old[key]["particulars1"] != new[key]["particulars1"] for key in old.keys() & new.keys()),
        "new_row_end_to_receipt_seconds": _summary(ended_lags),
        "event_publication_and_settlement_times_available": False,
    }


def _historical_edited_event(capture, event_date, peak_hhmm):
    report = capture.body.decode("ascii")
    created_text = re.search(r"^:Created: (.+)$", report, re.MULTILINE)[1].strip()
    created_at = datetime.strptime(created_text, "%Y %b %d %H%M UT").replace(tzinfo=UTC)
    pattern = rf"^\d{{4}}\s+[+*=]?\s*(\d{{4}})\s+{peak_hhmm}\s+(\d{{4}})\s+(G\d+)\s+\d+\s+XRA\s+\S+\s+(\S+)"
    onset, end, satellite, flare_class = re.search(pattern, report, re.MULTILINE).groups()
    onset_at = _timestamp(f"{event_date}T{onset[:2]}:{onset[2:]}:00Z")
    ended_at = _timestamp(f"{event_date}T{end[:2]}:{end[2:]}:00Z")
    return {"satellite": satellite, "class": flare_class, "onset_utc": onset_at.isoformat(),
            "end_utc": ended_at.isoformat(), "report_created_utc": created_at.isoformat(),
            "event_end_to_report_creation_seconds": (created_at - ended_at).total_seconds()}


def run_pilot(manifest, root):
    captures = {entry["file"]: _capture(root, entry) for entry in manifest["captures"]}
    live = {name: read_swpc(captures[name]) for name in manifest["swpc_captures"]}
    archive_lag = timedelta(hours=manifest["archive_reconstruction_lag_hours"])
    archive = {name: read_archive(captures[name], reconstruction_lag=archive_lag)
               for name in manifest["archive_captures"]}
    report = {"archive": {}, "swpc": {}, "overlaps": {}, "labels": {}, "poll_overlap": []}
    for name, rows in archive.items():
        start = min(row.sample_at_utc for row in rows).replace(hour=0, minute=0)
        report["archive"][name] = _coverage(rows, start, start + timedelta(days=1))
    for name, rows in live.items():
        end = max(row.bucket_end_utc for row in rows)
        width = timedelta(days=7) if "warm" in name else timedelta(hours=6)
        coverage = {satellite: _coverage([row for row in rows if row.satellite_id == satellite], end - width, end)
                    for satellite in sorted({row.satellite_id for row in rows})}
        report["swpc"][name] = {"coverage": coverage, "latest_bucket_end_utc": end.isoformat(),
                                "latest_bucket_end_to_receipt_seconds": (captures[name].received_at_utc - end).total_seconds()}

    primary_names = manifest["primary_sequence"]
    collected = tuple(row for name in primary_names for row in live[name])
    snapshot = build_snapshot(collected, source_manifest_id=manifest["manifest_id"])
    latest_capture_at = captures[primary_names[-1]].received_at_utc
    warm_start_end = max(row.sample_at_utc for row in live[primary_names[0]])
    newly_seen = [row for row in snapshot.observations if row.revision == 0
                  and row.sample_at_utc > warm_start_end]
    for left_name, right_name in pairwise(primary_names):
        left = {row.identity: row for row in live[left_name]}
        right = {row.identity: row for row in live[right_name]}
        common = left.keys() & right.keys()
        report["poll_overlap"].append({"earlier": left_name, "later": right_name, "overlapping_rows": len(common),
                                      "changed_flux_or_flags": sum(
                                          (left[k].flux_w_m2, left[k].quality_flags) != (right[k].flux_w_m2, right[k].quality_flags)
                                          for k in common)})
    report["primary_snapshot"] = {
        "id": snapshot.snapshot_id, "rows": len(snapshot.observations), "revisions_after_initial": sum(
            row.revision > 0 for row in snapshot.observations),
        "repeated_rows": len(collected) - len(snapshot.observations),
        "new_sample_bucket_end_to_first_seen_seconds": _summary([
            (row.available_at_utc - row.bucket_end_utc).total_seconds() for row in newly_seen]),
        "nominal_probe_at_utc": latest_capture_at.replace(minute=0, second=0, microsecond=0).isoformat(),
        "probe_cutoff_utc": latest_capture_at.isoformat(),
        "eligible_rows_at_probe": len(snapshot.eligible_observations(latest_capture_at)),
        "forecast_issued_at_utc": None,
    }

    by_capture = live | archive
    for overlap in manifest["flux_overlaps"]:
        report["overlaps"][overlap["name"]] = _compare_flux(
            [row for name in overlap["left"] for row in by_capture[name]],
            [row for name in overlap["right"] for row in by_capture[name]],
        )
    benchmark = list(_csv(captures[manifest["benchmark"]].body))
    for sample in manifest["label_windows"]:
        report["labels"][sample["name"]] = _label_comparison(
            benchmark, _csv(captures[sample["catalog"]].body), _timestamp(sample["start"]), _timestamp(sample["end"]),
        )
    report["edited_events"] = _edited_comparison(*(captures[name] for name in manifest["edited_event_captures"]))
    historical = manifest["historical_edited_event"]
    report["historical_edited_event"] = _historical_edited_event(
        captures[historical["file"]], historical["date"], historical["peak_hhmm"],
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("configs/data/e01-pilot.json"))
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw/e01"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = run_pilot(json.loads(args.manifest.read_text(encoding="utf-8")), args.raw_dir)
    encoded = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
