"""Late, verification-only check against NCEI composite onsets and science XRS data."""

from bisect import bisect_right
from collections import Counter
from datetime import UTC
from hashlib import sha256
import json
from pathlib import Path

from netCDF4 import Dataset, num2date
import numpy as np

from helioguard.data.acquire import _write, archive_sources
from helioguard.data.archive_development import _json, _manifest
from helioguard.data.development import M1_FLUX_W_M2
from helioguard.data.e01 import _capture
from helioguard.data.edition_study import OUTPUT
from helioguard.data.events import is_m1_plus
from helioguard.data.labels import HORIZON, build_outcome_label, read_noaa_composite
from helioguard.data.records import CoverageWindow, IssueContext
from helioguard.data.xrs import MINUTE
from .diagnostics import paired
from .metrics import probability_metrics
from .splits import utc, utc_text
from .study import load_study

CONFIG = Path("configs/data/composite-check-v1.json")
SOURCES = Path("data/raw/composite-check-v1")


def _science_flux(capture, satellite, start, stop):
    series = np.full((stop - start) // MINUTE, np.nan)
    with Dataset("science.nc", memory=capture.body) as data:
        clock = data["time"]
        first = num2date(clock[0], clock.units, only_use_cftime_datetimes=False).replace(tzinfo=UTC)
        if (data.platform.lower() != f"g{satellite}" or data["xrsb_flux"].units != "W/m2"
                or (first - start) % MINUTE or not np.all(np.diff(clock[:]) == 60)):
            raise ValueError("Invalid independent verification series")
        offset = (start - first) // MINUTE
        if offset < 0 or len(clock) < offset + len(series):
            raise ValueError("Verification series does not cover the audit")
        span = slice(offset, offset + len(series))
        flux = data["xrsb_flux"][span].filled(np.nan)
        flags = data["xrsb_flag"][span].filled(255)
        electrons = data["electron_correction_flag"][span].filled(65535)
        good = (flags == 0) & ((electrons & 23) == 0) & (flux > 0) & np.isfinite(flux)
        series[good] = flux[good]
    return series


def _evidence(start_index, candidates, fluxes, audit_start, tolerance):
    horizon = slice(start_index, start_index + HORIZON // MINUTE + 1)
    if not np.isfinite(np.fmax(fluxes["GOES-18"][horizon], fluxes["GOES-19"][horizon])).all():
        return "missing_dual_coverage"
    strong = [event for event in candidates if is_m1_plus(event.reported_class)]
    if not strong:
        if any(np.any(series[horizon] >= M1_FLUX_W_M2) for series in fluxes.values()):
            return "strong_flux_without_new_onset"
        return None
    for event in strong:
        if event.source_satellite not in fluxes or event.peak_at_utc is None:
            return "unknown_peak_source"
        peak = (event.peak_at_utc - audit_start) // MINUTE
        support = slice(max(0, peak - tolerance), peak + tolerance + 1)
        if not any(np.any(series[support] >= M1_FLUX_W_M2) for name, series in fluxes.items()
                   if name != event.source_satellite):
            return "independent_peak_disagreement"
    return None


def run():
    config_body = CONFIG.read_bytes()
    config = json.loads(config_body)
    predictions = (OUTPUT / "audit-predictions.jsonl").read_bytes()
    if sha256(predictions).hexdigest() != config["frozen_predictions_sha256"]:
        raise ValueError("The forecast file differs from the frozen pre-verification predictions")
    study = load_study()
    block = study.split.blocks["audit"]
    if (utc(config["start_at_utc"]), utc(config["stop_at_utc"])) != (block.start, block.end):
        raise ValueError("Late catalog is restricted to the development audit")
    lock, entries = _manifest(SOURCES, archive_sources(config), config["dataset_id"], sha256(config_body).hexdigest())
    if lock != CONFIG.with_suffix(".lock.json").read_bytes():
        raise ValueError("Verification input lock differs from the pinned release")
    captures = [_capture(SOURCES, row) for row in entries]
    catalog_id = f"noaa-composite-2025:{captures[0].sha256}"
    events = sorted(read_noaa_composite(captures[0], catalog_id=catalog_id), key=lambda e: e.onset_at_utc)
    stamps = [event.onset_at_utc for event in events]
    maturity = max(capture.received_at_utc for capture in captures)
    version = "late-check-v1:" + sha256(lock).hexdigest()
    fluxes = {f"GOES-{entry['satellite']}": _science_flux(capture, entry["satellite"], block.start, block.end)
              for entry, capture in zip(entries[1:], captures[1:], strict=True)}
    estimates = {row["issue_id"]: row["probabilities"] for row in map(json.loads, predictions.splitlines())}
    decision = json.loads((OUTPUT / "frozen-decision.json").read_bytes())
    verified, ids, labels = [], set(), []
    counts, membership = Counter(), Counter()
    for row in study.rows("audit"):
        issue = IssueContext.model_validate(row["issue"])
        start = issue.issued_at_utc
        end = start + HORIZON
        candidates = events[bisect_right(stamps, start):bisect_right(stamps, end)]
        raw = int(any(is_m1_plus(event.reported_class) for event in candidates))
        membership[f"composite_{raw}_edition_{row['label']['y']}"] += 1
        reason = _evidence((start - block.start) // MINUTE, candidates, fluxes, block.start, config["tolerance_minutes"])
        coverage = CoverageWindow(catalog_id=catalog_id, start_at_utc=start, end_at_utc=end,
                                  available_at_utc=maturity, state="unknown" if reason else "verified")
        label = build_outcome_label(issue, candidates, label_version=version, coverage=coverage, as_of=maturity)
        if reason:
            label = label.model_copy(update={"reason": reason})
        labels.append(_json(label.model_dump(mode="json")))
        counts[reason or label.state] += 1
        if label.y is None:
            continue
        ids.update(label.event_ids)
        counts["edition_disagreements"] += label.y != row["label"]["y"]
        verified.append(dict(row, label=label.model_dump(mode="json")))
    if not verified:
        raise ValueError("The independent check yielded no verified issues")
    methods = ("selected", "climatology", "xrs_persistence", "flux_deciles", "identity", "full_logit")
    scored = {method: [estimates[row["issue"]["issue_id"]][method] for row in verified] for method in methods}
    y = [row["label"]["y"] for row in verified]
    metrics = {name: probability_metrics(y, probabilities, threshold=decision["thresholds"][name])
               for name, probabilities in scored.items()}
    for row in metrics.values():
        row["brier_skill_vs_reference"] = 1 - row["brier_score"] / metrics["climatology"]["brier_score"]
    result = {
        "claim_state": "late_retrospective_verification_only", "prediction_sha256": config["frozen_predictions_sha256"],
        "label_version": version, "mature_at_utc": utc_text(maturity), "matched_edition_grid": len(labels),
        "counts": dict(counts), "raw_catalog_membership": dict(membership),
        "distinct_onsets": len(ids), "metrics": metrics,
        "paired_weekly": [paired(verified, scored, "selected", name, study.protocol) for name in methods[1:]],
    }
    _write(OUTPUT / "late-2025-labels.jsonl", b"".join(labels))
    _write(OUTPUT / "late-2025-check.json", _json(result))
    return result


if __name__ == "__main__":
    report = run()
    print(report["counts"], report["distinct_onsets"], report["metrics"]["selected"])
