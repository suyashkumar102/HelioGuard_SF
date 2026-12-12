"""Supplemental prequential quiet-event, latency, parity and endpoint checks."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from helioguard.data.acquire import _write
from helioguard.data.archive_development import _json
from helioguard.data.edition_study import OUTPUT, read_tape
from helioguard.data.records import IssueContext
from helioguard.data.snapshots import InputSnapshot
from helioguard.data.xrs import MINUTE
from helioguard.features import build_issue_features
from helioguard.features.temporal import SPEC, DELAY, LOOKBACK, minute_features, window_end
from helioguard.models import load_bundle, score_issue
from helioguard.models.experiment import CORE, baseline_predictions, fit_model, supported
from .diagnostics import quiet_study, threshold_for
from .metrics import probability_metrics
from .splits import utc, utc_text
from .study import load_study


def _historical_rows(rows, start, stop, *, require_known=True):
    def eligible(record):
        label = record["label"]
        if not start <= utc(record["issue"]["issued_at_utc"]) < stop:
            return False
        if utc(label["horizon_end_utc"]) + timedelta(hours=73) >= stop:
            return False
        return not require_known or (label["state"] == "verified" and utc(label["mature_at_utc"]) < stop)
    return [record for record in rows if eligible(record)]


def prequential_quiet(study):
    """Exploratory expansion on earlier quarters, independent of the late audit."""
    boundaries = [datetime(year, month, 1, tzinfo=UTC)
                  for year in (2023, 2024, 2025) for month in (1, 4, 7, 10)
                  if (2023, 4) <= (year, month) <= (2025, 7)]
    earlier = supported([row for row in study.issues.values()
                         if utc(row["issue"]["issued_at_utc"]) < study.split.blocks["audit"].start])
    all_issued, verified, folds = [], [], []
    issued_scores, known_scores, cuts = defaultdict(list), defaultdict(list), defaultdict(dict)
    for decision_start, start, end in zip(boundaries, boundaries[1:], boundaries[2:]):
        train = _historical_rows(earlier, study.split.blocks["train"].start, decision_start)
        decision = _historical_rows(earlier, decision_start, start)
        issued = _historical_rows(earlier, start, end, require_known=False)
        known = _historical_rows(earlier, start, end)
        known_ids = {row["issue"]["issue_id"] for row in known}
        if any(len({r["label"]["y"] for r in block}) < 2 for block in (train, decision)):
            raise ValueError("Missing outcome support in a rolling development fold")
        scores = baseline_predictions(train, decision + issued)
        scores = {"xrs_persistence": scores["xrs_persistence"]}
        for name in ("history_logit", "core_logit", "full_logit", "plus_ewma", "plus_cusum"):
            columns = {"plus_ewma": CORE + ("ewma_change",), "plus_cusum": CORE + ("upward_cusum",)}.get(name)
            model = fit_model("full_logit" if columns else name, train, study.protocol["seed"], columns=columns)
            scores[name] = model.probabilities(decision + issued)
        fold_cuts = {}
        for name, values in scores.items():
            cut = threshold_for(decision, values[:len(decision)], study.protocol["threshold_grid"])
            fold_cuts[name] = cut
            for row, score in zip(issued, values[len(decision):], strict=True):
                key = row["issue"]["issue_id"]
                cuts[name][key] = cut
                issued_scores[name].append(score)
                if key in known_ids:
                    known_scores[name].append(score)
        all_issued.extend(issued)
        verified.extend(known)
        folds.append({"train_before": utc_text(decision_start), "threshold_before": utc_text(start),
                      "evaluation_stop": utc_text(end), "train": len(train), "decision": len(decision),
                      "issued": len(issued), "verified": len(known), "thresholds": fold_cuts})
    return {"folds": folds, "quiet": quiet_study(verified, known_scores, cuts, study,
                                               issuance_rows=all_issued, issuance_scores=issued_scores)}


def latency_and_parity(study, bundle, delays=(4, 8, 10)):
    tape = read_tape()
    audit = study.rows("audit")
    probes = []
    for row in audit[::600]:
        issue = IssueContext.model_validate(row["issue"])
        begin = window_end(issue) - LOOKBACK * MINUTE
        # Include open and late minutes as a direct cutoff probe.
        observations = tuple(tape.observations(begin, issue.input_cutoff_utc + MINUTE))
        snapshot = InputSnapshot(snapshot_id=tape.snapshot_id, source_manifest_id=tape.snapshot_id,
                                 availability_basis="reconstructed", observations=observations)
        rebuilt = build_issue_features(snapshot, issue, SPEC)
        if row["feature"] != rebuilt.model_dump(mode="json"):
            raise ValueError("Batch and individual snapshot paths disagree")
        probes.append(issue.issue_id)
    sensitivity = {}
    for delay in delays:
        if not isinstance(delay, int) or delay < 0:
            raise ValueError("A simulated delivery delay must be a nonnegative integer")
        scores, truth = [], []
        for row in audit:
            issue = IssueContext.model_validate(row["issue"])
            if delay <= DELAY:
                # The frozen four-minute model window is already complete under
                # earlier delivery. Do not extend it toward the issue time.
                feature = row["feature"]
            else:
                a, b = (band.copy() for band in tape.window(issue))
                a[-(delay - DELAY):] = b[-(delay - DELAY):] = np.nan
                feature = minute_features(a, b, issue, tape.snapshot_id).model_dump(mode="json")
            if feature["quality"]["state"] == "unavailable":
                continue
            projected = dict(feature, values={key: feature["values"][key] for key in bundle.feature_names})
            scores.append(score_issue(projected, bundle)["probability"])
            truth.append(row["label"]["y"])
        sensitivity[delay] = {"eligible_control": len(audit), "abstained": len(audit) - len(scores),
                              "metrics_on_remaining": probability_metrics(truth, scores)}
    return {"identical_snapshot_probes": probes, "lag_minutes": sensitivity}


def endpoint_check(study, composite_path):
    if not composite_path.is_file():
        return {"state": "original audit unavailable"}
    if sha256(composite_path.read_bytes()).hexdigest() != "13f7eb3c7545a528f8be4fac5853a548ebbcf1d958cfc648ec03c41dabe0d784":
        raise ValueError("Unexpected Q2 comparison file")
    support, membership, disagreements = Counter(), Counter(), []
    with composite_path.open("rb") as stream:
        for line in stream:
            old = json.loads(line)
            key = old["issue_id"]
            original, proxy = old["label"]["y"], study.issues[key]["label"]["y"]
            support[f"composite_{original}_edition_{proxy}"] += 1
            # A catalog match is descriptive only. Keep XRS-screened outcomes separate.
            if proxy is not None:
                raw = int(bool(old["label"]["event_ids"]))
                membership[f"composite_{raw}_edition_{proxy}"] += 1
            if original is not None and proxy is not None and original != proxy:
                disagreements.append(key)
    return {"cross_tab": dict(support), "raw_catalog_membership": dict(membership),
            "disagreement_issue_ids": disagreements}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--latency-only", action="store_true",
                        help="Print the extended archive delay audit without rewriting earlier evidence")
    args = parser.parse_args()
    study = load_study(args.output)
    pointer = json.loads((args.output / "artifact.json").read_bytes())
    bundle = load_bundle(pointer["manifest"], expected_sha256=pointer["sha256"])
    with threadpool_limits(limits=1):
        if args.latency_only:
            report = latency_and_parity(study, bundle, delays=(2, 4, 6, 8, 10, 15))
            print(json.dumps({"scope": "simulated archived delivery with fixed model window",
                              "live_transfer": "unverified", **report}, indent=2))
            return
        result = {
            "dataset": study.dataset["split_id"],
            "rolling": prequential_quiet(study),
            "operating_checks": latency_and_parity(study, bundle),
            "endpoint": endpoint_check(study, args.output.parent / "archive-development-v1" / "issues.jsonl"),
        }
    _write(args.output / "sensitivity.json", _json(result))
    print(json.dumps(result["operating_checks"], indent=2))


if __name__ == "__main__":
    main()
