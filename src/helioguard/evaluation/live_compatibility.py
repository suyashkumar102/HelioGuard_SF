"""Compare the operational archive and SWPC at matched post-holdout GOES-18 minutes."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np
from netCDF4 import Dataset, num2date

from helioguard.data.edition_study import OUTPUT, read_protocol
from helioguard.data.receipts import read_receipts
from helioguard.data.records import IssueContext, TARGET_ID
from helioguard.data.xrs import MINUTE, SWPC_BASE, read_swpc
from helioguard.features.temporal import DELAY, LIVE, LOOKBACK, OPERATIONAL, SPEC, minute_features
from helioguard.models import load_bundle, score_issue
from helioguard.models.experiment import baseline_predictions
from helioguard.models.live_transfer import SOURCE_XRS_FEATURES, TRANSFER_VERSION, qualification_failures

from .splits import utc_text
from .study import load_study


DAY_FILE = re.compile(r"dn_xrsf-l2-avg1m_g18_d(\d{8})_v2-2-2\.nc")
ARCHIVE_BASE = "https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes/goes18/l2/data/xrsf-l2-avg1m"
SWPC_SEVEN_DAYS = f"{SWPC_BASE}/primary/xrays-7-day.json"
HOUR = timedelta(hours=1)
BANDS = ("xrs_a", "xrs_b")


def operational_rows(root: Path, stamp: datetime, archive_start: datetime):
    rows, sources = {}, []
    for receipt in read_receipts(root, through=stamp):
        name = receipt.url.rsplit("/", 1)[-1]
        match = DAY_FILE.fullmatch(name)
        if not match or receipt.state != "accepted":
            raise ValueError("Expected an accepted NCEI operational daily receipt")
        day = datetime.strptime(match.group(1), "%Y%m%d").replace(tzinfo=UTC)
        if (day < archive_start or day + timedelta(days=1) > receipt.received_at_utc
                or receipt.url != f"{ARCHIVE_BASE}/{day:%Y/%m}/{name}"):
            raise ValueError("Comparison archive is outside the allowed post-holdout date range or source")
        capture = receipt.read(root)
        with Dataset("goes18.nc", memory=capture.body) as dataset:
            time = dataset["time"]
            times = [d.replace(tzinfo=UTC) for d in num2date(time[:], time.units, only_use_cftime_datetimes=False)]
            if dataset.platform.lower() != "g18" or times != [day + k * MINUTE for k in range(1440)]:
                raise ValueError("Operational archive lacks the expected daily GOES-18 minute grid")
            electron = dataset["electron_correction_flag"][:].filled(65535)
            for stem, band, significant in (("xrsa", "xrs_a", 8), ("xrsb", "xrs_b", 16)):
                flux = dataset[f"{stem}_flux"]
                if flux.units != "W/m2":
                    raise ValueError("Unexpected archive irradiance units")
                values = flux[:].filled(np.nan).astype(float)
                usable = (dataset[f"{stem}_flag"][:].filled(255) == 0) & ((electron & (7 | significant)) == 0)
                for time_at, value in zip(times, np.where(usable & (values > 0), values, np.nan), strict=True):
                    key = (time_at, band)
                    if key in rows:
                        raise ValueError("Overlapping operational day files")
                    rows[key] = value
        sources.append({"url": capture.url, "sha256": capture.sha256, "received_at_utc": utc_text(capture.received_at_utc)})
    if not rows:
        raise ValueError("Operational day receipts are required")
    return rows, sources


def swpc_rows(root: Path, stamp: datetime, archive_start: datetime):
    eligible = [row for row in read_receipts(root, through=stamp, since=archive_start)
                if row.state == "accepted" and row.url == SWPC_SEVEN_DAYS]
    if not eligible:
        raise ValueError("A current GOES primary seven-day receipt is required")
    capture = eligible[-1].read(root)
    rows = {}
    for row in read_swpc(capture):
        if row.satellite_id != LIVE[1] or row.sample_at_utc < archive_start:
            raise ValueError("Comparison cannot mix satellites or touch the sealed interval")
        if row.bucket_end_utc > capture.received_at_utc:
            continue
        key = (row.sample_at_utc, row.band)
        if key in rows:
            raise ValueError("Ambiguous minute in the SWPC comparison capture")
        rows[key] = np.nan if row.quality_flags or row.flux_w_m2 is None else row.flux_w_m2
    if not rows:
        raise ValueError("No closed SWPC comparison minutes")
    return rows, capture


def matched_windows(archive, live, bundle):
    # These are aligned product comparisons, with the research delay applied symmetrically.
    # The captured feed was retrieved later than these issue times.
    overlap = archive.keys() & live.keys()
    b_slots = [sample for sample, band in overlap if band == "xrs_b"]
    if not b_slots:
        raise ValueError("No overlapping GOES-18 XRS-B minutes")
    warm = min(b_slots) + (LOOKBACK + DELAY) * MINUTE
    first = warm.replace(minute=0)
    if first < warm:
        first += HOUR
    stop = max(b_slots) + (1 + DELAY) * MINUTE
    portable = replace(bundle, source=None)
    differences, pairs = [], []
    quality = Counter()
    feature_delta = dict.fromkeys(bundle.feature_names, 0.0)
    persistence_disagreement = excursions = quiet = archive_eligible = null_disagreements = 0
    for step in range(max(0, int((stop - first) // HOUR + 1))):
        issued = first + step * HOUR
        issue = IssueContext(issue_id=utc_text(issued), nominal_issue_at_utc=issued,
                             issued_at_utc=issued, input_cutoff_utc=issued)
        begin = issued - (LOOKBACK + DELAY) * MINUTE
        slots = [begin + n * MINUTE for n in range(LOOKBACK)]
        reference, current = [
            minute_features(
                *(np.array([rows.get((t, b), np.nan) for t in slots]) for b in BANDS),
                issue, f"transfer:{source[0]}", source=source,
            )
            for rows, source in ((archive, OPERATIONAL), (live, LIVE))
        ]
        quality[f"{reference.quality.state}/{current.quality.state}"] += 1
        if reference.quality.state == "unavailable":
            continue
        archive_eligible += 1
        if current.quality.state == "unavailable":
            continue
        scores = []
        for row in (reference, current):
            payload = row.model_dump(mode="json")
            payload["values"] = {key: row.values[key] for key in bundle.feature_names}
            scores.append(score_issue(payload, portable)["probability"])
        for name in bundle.feature_names:
            a, b = reference.values[name], current.values[name]
            if (a is None) != (b is None):
                null_disagreements += 1
            elif a is not None and b is not None:
                feature_delta[name] = max(feature_delta[name], abs(a - b))
        excursions += bool(reference.values["m_episodes_72h"] and current.values["m_episodes_72h"])
        quiet += reference.values["m_episodes_72h"] == current.values["m_episodes_72h"] == 0
        persistence_disagreement += (reference.values["peak_24h"] >= -5) != (current.values["peak_24h"] >= -5)
        differences.append(abs(scores[0] - scores[1]))
        pairs.append(issued)
    masks = {
        band: dict(Counter(f"{int(np.isfinite(archive[key]))}/{int(np.isfinite(live[key]))}"
                           for key in overlap if key[1] == band))
        for band in BANDS
    }
    result = {
        "paired_issues": len(pairs), "archive_eligible_issues": archive_eligible,
        "paired_utc_days": len({t.date() for t in pairs}), "paired_with_m_excursions": excursions,
        "paired_without_m_excursions": quiet,
        "persistence_bin_disagreements": persistence_disagreement,
        "selected_feature_null_disagreements": null_disagreements,
        "p95_probability_delta": float(np.quantile(differences, .95)) if differences else None,
        "max_probability_delta": max(differences, default=None),
        "max_feature_delta": feature_delta, "window_quality_archive_swpc": dict(quality),
        "minute_masks_archive_swpc": masks,
    }
    return first, stop, result


def audit(root: Path, study_path: Path) -> dict:
    now = datetime.now(UTC)
    _, blocks = read_protocol()
    earliest = blocks["final_test"].end
    archive, sources = operational_rows(root / "archive", now, earliest)
    live, capture = swpc_rows(root / "swpc", now, earliest)
    study = load_study(study_path)
    model = json.loads((study_path / "artifact.json").read_bytes())
    bundle = load_bundle(model["manifest"], expected_sha256=model["sha256"])
    if bundle.scope != "hindcast_only" or bundle.feature_names != SOURCE_XRS_FEATURES or bundle.calibrator is None:
        raise ValueError("Expected the frozen calibrated nine-feature research model")
    start, stop, metrics = matched_windows(archive, live, bundle)
    train = study.rows("train") + study.rows("selection")
    probes = [next(row for row in train if (row["feature"]["values"]["peak_24h"] >= -5) == wet)
              for wet in (False, True)]
    rates = baseline_predictions(train, probes)["xrs_persistence"]
    failures = qualification_failures(metrics)
    return {
        "schema_version": TRANSFER_VERSION, "target_id": TARGET_ID, "parent_bundle_id": bundle.bundle_id,
        "parent_manifest_sha256": model["sha256"], "feature_names": list(bundle.feature_names),
        "feature_schema_id": SPEC.feature_schema_id, "quality_policy_id": SPEC.policy.quality_policy_id,
        "archive_source": list(OPERATIONAL), "live_source": list(LIVE),
        "comparison_start_utc": utc_text(start), "comparison_end_utc": utc_text(stop),
        "live_capture_received_at_utc": utc_text(capture.received_at_utc),
        "live_capture_url": capture.url, "live_capture_sha256": capture.sha256,
        "assessed_at_utc": utc_text(now), "archive_receipts": sources, "metrics": metrics,
        "xrs_persistence": rates, "qualification_failures": failures,
        "scope": "Matched retrospective input transfer only. Prospective forecast outcomes were not used.",
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture_root", type=Path)
    parser.add_argument("--study", type=Path, default=OUTPUT)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.capture_root, args.study)
    payload = json.dumps(report, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n"
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open("xb") as stream:
        stream.write(payload)
    print(json.dumps({"report": str(args.report), "sha256": sha256(payload).hexdigest(),
                      "metrics": report["metrics"], "qualification_failures": report["qualification_failures"]}))


if __name__ == "__main__":
    main()
