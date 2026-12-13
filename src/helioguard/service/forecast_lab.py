"""Read-only forecast inspection and whole-vector sensitivity for the pinned GOES-18 refit."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from hashlib import sha256
import json
from math import fsum, isclose, isfinite
from pathlib import Path
import re
import sqlite3

import numpy as np

from helioguard.calibration.sigmoid import sigmoid
from helioguard.data.records import IssueContext
from helioguard.data.snapshots import InputSnapshot, seal_snapshot
from helioguard.features.temporal import (
    COLUMNS, DELAY, LOOKBACK, OPERATIONAL, SPEC, minute_features, snapshot_features, window_end,
)
from helioguard.service.cases import RUN, research_ledger
from helioguard.models.bundle import load_bundle, score_issue, standardized_inputs
from helioguard.models.live_transfer import load_experimental_bundle
from helioguard.service.read import iso_utc, parse_utc
from helioguard.service.research_risk import classify, same_sequence
from helioguard.service.upload_forecast import MANIFEST, MANIFEST_SHA256


TRANSFER_SHA = "94e817471f9d933470c8645f739b6e43d2935dfa180b6d4f44c77d16527796b5"
DEVELOPMENT_SHA = "686fe586432fd32c86eadca89fec1eea745ab5b28cd7beabdcb079b3e3c64ac4"
TOLERANCE = 1e-9
FEATURE_DETAILS = {
    "median_6h": ("Typical X-rays", "Median of the long-band X-ray readings during the preceding six hours."),
    "floor_24h": ("Daily X-ray background", "10th percentile of long-band readings during the preceding day."),
    "floor_72h": ("Three-day X-ray background", "10th percentile of long-band readings during the preceding three days."),
    "peak_1h": ("Hourly X-ray peak", "Highest usable long-band X-ray reading during the preceding hour."),
    "peak_6h": ("Six-hour X-ray peak", "Highest usable long-band X-ray reading during the preceding six hours."),
    "peak_24h": ("Daily X-ray peak", "Highest usable long-band X-ray reading during the preceding day."),
    "peak_72h": ("Three-day X-ray peak", "Highest usable long-band X-ray reading during the preceding three days."),
    "m_episodes_24h": ("Strong X-ray excursions, one day", "Number of excursions reaching M1.0 flux in one day, grouped across gaps shorter than 30 minutes."),
    "m_episodes_72h": ("Strong X-ray excursions, three days", "Number of excursions reaching M1.0 flux in three days, grouped across gaps shorter than 30 minutes."),
}


def _verify_close(actual, stored):
    if stored is None or not isclose(actual, stored, abs_tol=TOLERANCE, rel_tol=0):
        raise ValueError("Reconstruction did not match the forecast saved at issue time")


def _inspect(record, bundle, root):
    snapshot_id = record.get("snapshot_id") or ""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", snapshot_id):
        raise ValueError("The issued forecast has no sealed snapshot")
    snapshot = InputSnapshot.model_validate_json((root / f"{snapshot_id[7:]}.json").read_bytes())
    if snapshot.availability_basis != "observed" or seal_snapshot(snapshot).snapshot_id != snapshot_id:
        raise ValueError("Live input snapshot failed validation")
    issue = IssueContext.model_validate({name: record[name] for name in IssueContext.model_fields if name in record})
    feature = snapshot_features(snapshot, issue, SPEC).model_dump(mode="json")
    feature["values"] = {name: feature["values"][name] for name in bundle.feature_names}
    if any(value is None for value in feature["values"].values()):
        raise ValueError("A required recorded feature is unavailable")
    result = score_issue(feature, bundle)
    terms = _terms(feature["values"], bundle)
    saved = record.get("explanation") or {}
    score = result["explanation"]["output_value"]
    _verify_close(score, saved.get("output_value"))
    _verify_close(bundle.intercept, saved.get("base_value"))
    _verify_close(fsum([bundle.intercept, *(row["contribution"] for row in terms)]), score)
    _verify_close(result["probability"], record["probability"])
    actual_groups = {item["feature_group"]: item["value"] for item in result["explanation"]["contributions"]}
    saved_groups = {item["feature_group"]: item["value"] for item in saved.get("contributions", [])}
    if actual_groups.keys() != saved_groups.keys():
        raise ValueError("Recorded contribution groups do not match the model")
    for group, value in actual_groups.items():
        _verify_close(value, saved_groups[group])
    return {
        "features": terms, "groups": result["explanation"]["contributions"], "starting_score": bundle.intercept,
        "raw_score": score, "uncalibrated_probability": sigmoid(score), "probability": result["probability"],
        "calibration_slope": bundle.calibrator.slope, "calibration_intercept": bundle.calibrator.intercept,
        "input_channels": ["XRS-B"], "probability_parity_error": abs(result["probability"] - record["probability"]),
    }


def _terms(values, bundle):
    standardized = standardized_inputs(values, bundle)
    return [
        {
            "name": name, "label": FEATURE_DETAILS[name][0], "meaning": FEATURE_DETAILS[name][1],
            "group": group, "window_minutes": COLUMNS[name][1], "unit": "count" if COLUMNS[name][2] == "count" else "log10 W/m2",
            "value": values[name], "standardized_value": normalized, "contribution": coefficient * normalized,
            "reference_low": bounds[0], "reference_high": bounds[1],
            "outside_reference": not bounds[0] <= values[name] <= bounds[1],
        }
        for name, group, normalized, coefficient, bounds in zip(
            bundle.feature_names, bundle.groups, standardized, bundle.coefficients, bundle.training_ranges, strict=True,
        )
    ]


@lru_cache(maxsize=2)
def _development_rows(path: Path, _version: tuple[int, int]):
    """Use a pre-2026 audit slice, one snapshot per UTC day. No outcome labels enter the lab."""
    digest = sha256()
    rows = []
    with path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            row = json.loads(line)
            stamp = row["issue"]["issued_at_utc"]
            if "2025-08-01" <= stamp < "2026-01-01" and stamp[11:16] == "12:00":
                rows.append(row["feature"])
    if digest.hexdigest() != DEVELOPMENT_SHA:
        raise ValueError("The scenario archive did not match the approved development export")
    return rows


@lru_cache(maxsize=1)
def _checkpoint_rows():
    """Rebuild noon inputs from the checksum-verified replay archive, never its outcomes."""
    start = datetime(2025, 8, 1, 12, tzinfo=UTC)
    stop = datetime(2026, 1, 1, tzinfo=UTC)
    first = start - timedelta(minutes=DELAY + LOOKBACK)
    size = int((stop - first).total_seconds() // 60)
    series = {band: np.full(size, np.nan) for band in ("xrs_a", "xrs_b")}
    # The frozen GOES stream has one revision and a reconstructed four-minute
    # receipt lag. Reject late samples and leave gaps as NaN for minute_features.
    with closing(research_ledger()) as ledger:
        samples = ledger.connection.execute(
            """SELECT band, unixepoch(sample) AS stamp, json_extract(payload, '$.flux_w_m2') AS flux
               FROM observations WHERE stream=? AND product=? AND satellite=? AND revision=0
               AND unixepoch(bucket_end)=unixepoch(sample)+60
               AND unixepoch(available)<=unixepoch(bucket_end)+?
               AND json_array_length(payload, '$.quality_flags')=0""",
            (RUN, *OPERATIONAL, DELAY * 60),
        )
        origin = int(first.timestamp())
        for band, stamp, flux in samples:
            slot, seconds = divmod(stamp - origin, 60)
            if 0 <= slot < size and not seconds and flux is not None:
                series[band][slot] = flux
    rows = []
    at = start
    while at < stop:
        issue = IssueContext(issue_id=at.isoformat(), nominal_issue_at_utc=at,
                             issued_at_utc=at, input_cutoff_utc=at)
        end = int((window_end(issue) - first).total_seconds() // 60)
        window = slice(end - LOOKBACK, end)
        row = minute_features(series["xrs_a"][window], series["xrs_b"][window], issue, RUN)
        rows.append(row.model_dump(mode="json"))
        at += timedelta(days=1)
    return rows


def _scenarios(path, parent, current, record, cuts):
    try:
        if path is None:
            archive = _checkpoint_rows()
        else:
            stat = path.stat()
            archive = _development_rows(path, (stat.st_mtime_ns, stat.st_size))
    except (OSError, ValueError, KeyError, sqlite3.Error):
        return [], 0, "The pinned development observation archive could not be verified."
    eligible = []
    for row in archive:
        if (row["quality"]["state"] not in parent.supported_quality_states
                or tuple(row["quality"]["source"] or ()) != OPERATIONAL
                or row["feature_schema_id"] != parent.feature_schema_id
                or row["quality_policy_id"] != parent.quality_policy_id):
            continue
        values = {key: row["values"].get(key) for key in parent.feature_names}
        if any(value is None or not isfinite(value) or not lo <= value <= hi
               for value, (lo, hi) in zip(values.values(), parent.training_ranges, strict=True)):
            continue
        if values["m_episodes_24h"] or values["m_episodes_72h"]:
            continue
        eligible.append((row, values))
    if not eligible:
        return [], 0, "No complete quiet-window vectors matched the model’s central fitting ranges."
    ordered = sorted(eligible, key=lambda item: item[1]["median_6h"])
    picks = {round(i * (len(ordered) - 1) / 6) for i in range(7)}
    scenarios = []
    for i in sorted(picks):
        row, values = ordered[i]
        result = score_issue({**row, "values": values}, parent)
        p = result["probability"]
        label = ("Lowest background" if i == 0 else "Highest background" if i == len(ordered) - 1 else "Archive example")
        scenarios.append({
            "id": row["issue_id"], "observed_at_utc": row["input_cutoff_utc"], "label": label,
            "probability": p, "change_pp": (p - current["probability"]) * 100,
            "risk": classify({**record, **result, "quality": row["quality"]}, cuts=cuts),
            "crosses_research_threshold": (p >= cuts[1]) != (current["probability"] >= cuts[1]),
            "features": _terms(values, parent),
        })
    return scenarios, len(eligible), None


def forecast_details(record, previous, *, snapshot_root, scenario_source, cuts,
                     manifest_path=None, manifest_sha256=None, compatibility_path=None):
    if record["probability"] is None or record["availability"] == "unavailable":
        return None, "The collector withheld the probability for this issue."
    recorded_transfer = record.get("experimental_compatibility_sha256")
    if not recorded_transfer or (manifest_path is None and recorded_transfer != TRANSFER_SHA):
        return None, "This issue was scored with a different bundle. Its saved forecast remains available."
    if (manifest_path is None) != (manifest_sha256 is None):
        return None, "The local manifest path and its approved checksum must be configured together."
    path = manifest_path or MANIFEST
    pin = manifest_sha256 or MANIFEST_SHA256
    try:
        live = load_experimental_bundle(path, parent_sha256=pin,
                                        evidence_path=compatibility_path or path.with_name("live-compatibility.json"),
                                        evidence_sha256=recorded_transfer)
        if record["bundle_id"] != live.bundle_id or live.calibrator is None:
            raise ValueError("Model identity mismatch")
        current = _inspect(record, live, snapshot_root)
        parent = load_bundle(path, expected_sha256=pin)
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError):
        return None, "The issued score could not be reproduced from its sealed inputs and pinned model."
    evolution = None
    if same_sequence(record, previous) and previous["probability"] is not None:
        try:
            earlier = _inspect(previous, live, snapshot_root)
        except (OSError, ValueError, TypeError, KeyError, ArithmeticError):
            earlier = None
        if earlier is not None:
            changes = [
                {"name": now["name"], "label": now["label"], "previous_value": old["value"], "value": now["value"],
                 "change": now["contribution"] - old["contribution"]}
                for now, old in zip(current["features"], earlier["features"], strict=True)
            ]
            delta = current["raw_score"] - earlier["raw_score"]
            _verify_close(fsum(change["change"] for change in changes), delta)
            evolution = {
                "issued_at_utc": previous["issued_at_utc"], "probability": previous["probability"],
                "probability_delta_pp": (current["probability"] - previous["probability"]) * 100,
                "raw_score": earlier["raw_score"], "risk": classify(previous, cuts=cuts),
                "quality": (previous.get("quality") or {}).get("state"), "changes": changes,
            }
    scenarios, support, reason = _scenarios(scenario_source, parent, current, record, cuts)
    return {
        **current, "evolution": evolution, "scenarios": scenarios, "scenario_support": support,
        "scenario_unavailable_reason": reason, "research_threshold": cuts[1], "snapshot_id": record["snapshot_id"],
        "manifest_sha256": pin, "compatibility_sha256": recorded_transfer,
    }, None
