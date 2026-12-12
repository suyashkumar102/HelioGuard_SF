"""Reproducible chronological model, calibration and transition experiments."""

from argparse import ArgumentParser
from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.special import expit
from sklearn.isotonic import IsotonicRegression
from threadpoolctl import threadpool_limits

from helioguard.calibration.sigmoid import CalibrationScore, fit_sigmoid
from helioguard.data.acquire import _write
from helioguard.data.archive_development import _json
from helioguard.data.edition_study import OUTPUT
from helioguard.features.temporal import COLUMNS
from helioguard.models.experiment import (
    ALL, CANDIDATES, CORE, baseline_predictions, fit_model, outcomes, select_candidate, supported,
)
from helioguard.models.research_bundle import check_parity, export_bundle, portable_model
from .diagnostics import lead_sensitivity, paired, quiet_study, reliability_intervals, shift_summary, threshold_for
from .metrics import evaluate_development, probability_metrics, reliability
from .splits import utc, utc_text
from .study import load_study
from .verification import development_view


def _metrics(y, predictions):
    scores = {name: probability_metrics(y, p) for name, p in predictions.items()}
    reference = scores["climatology"]["brier_score"]
    for result in scores.values():
        result["brier_skill_vs_reference"] = 1 - result["brier_score"] / reference if reference else None
    return scores


def selection_experiment(train, selection, seed):
    predictions = baseline_predictions(train, selection)
    timings = {}
    for name in CANDIDATES:
        model = fit_model(name, train, seed)
        before = perf_counter()
        predictions[name] = model.probabilities(selection)
        timings[name] = {"fit_seconds": model.fit_seconds, "predict_seconds": perf_counter() - before,
                         "features": len(model.names)}
    predictions["equal_blend"] = np.mean([predictions["full_logit"], predictions["lightgbm_7"]], axis=0).tolist()
    y = outcomes(selection)
    scores = _metrics(y, predictions)
    winner = select_candidate(scores)
    variants = {
        "drop_transition": CORE,
        "drop_growth": tuple(k for k in ALL if COLUMNS[k][0] != "growth"),
        "drop_background": tuple(k for k in ALL if COLUMNS[k][0] not in {"background", "growth", "transition"}),
        "drop_recent_activity": tuple(k for k in ALL if COLUMNS[k][0] != "recent activity"),
        "drop_cross_channel": tuple(k for k in ALL if COLUMNS[k][0] != "channel ratio"),
        "up_to_1h": tuple(k for k in ALL if COLUMNS[k][1] <= 60),
        "up_to_6h": tuple(k for k in ALL if COLUMNS[k][1] <= 360),
        "up_to_24h": tuple(k for k in ALL if COLUMNS[k][1] <= 1440),
        "plus_ewma": CORE + ("ewma_change",), "plus_cusum": CORE + ("upward_cusum",),
    }
    ablations = {}
    for name, names in variants.items():
        p = fit_model("full_logit", train, seed, columns=names).probabilities(selection)
        score = probability_metrics(y, p)
        ablations[name] = {"features": list(names), "brier_score": score["brier_score"],
                           "log_loss": score["log_loss"],
                           "delta_vs_full": score["brier_score"] - scores["full_logit"]["brier_score"]}
    return winner, scores, ablations, timings


def calibration_maps(study, model, rows):
    cutoff = study.split.blocks["calibration"].start - timedelta(seconds=1)
    margins = model.margin(rows)
    inputs = [CalibrationScore(row["issue"]["issue_id"], model.name, cutoff, float(margin))
              for row, margin in zip(rows, margins, strict=True)]
    fitted = fit_sigmoid(study.split, inputs, bundle_id=model.name, training_cutoff=cutoff)
    maps = {"identity": {}, "sigmoid": {"slope": fitted.slope, "intercept": fitted.intercept}}
    if study.support("calibration")["distinct_onset_days"] >= 60:
        iso = IsotonicRegression(out_of_bounds="clip", y_min=.0001, y_max=.9999).fit(margins, outcomes(rows))
        maps["isotonic"] = {"x": iso.X_thresholds_.tolist(), "y": iso.y_thresholds_.tolist()}
    return maps


def calibrate(margins, maps):
    predictions = {"identity": expit(margins).tolist()}
    sigmoid = maps["sigmoid"]
    predictions["sigmoid"] = expit(margins * sigmoid["slope"] + sigmoid["intercept"]).tolist()
    if "isotonic" in maps:
        iso = maps["isotonic"]
        predictions["isotonic"] = np.interp(margins, iso["x"], iso["y"]).tolist()
    return predictions


def choose_mapping(y, predictions):
    scores = {name: probability_metrics(y, p) for name, p in predictions.items()}
    raw = scores["identity"]
    valid = [name for name, result in scores.items() if result["brier_score"] < raw["brier_score"]
             and result["log_loss"] < raw["log_loss"]]
    return min(valid, key=lambda k: scores[k]["brier_score"], default="identity"), scores


def _predictions(fitted, train, rows, winner, maps):
    result = baseline_predictions(train, rows)
    for name, model in fitted.items():
        result[name] = model.probabilities(rows)
    return {**result, **calibrate(fitted[winner].margin(rows), maps)}


def _explain(model, rows):
    effects = model.contributions(rows)
    grouped = defaultdict(list)
    for index, name in enumerate(model.names):
        grouped[COLUMNS[name][0]].append(index)
    return {
        "scale": "log_odds", "reference": "training mean after train-only median imputation",
        "mean_absolute_effect": dict(zip(model.names, np.abs(effects).mean(axis=0).tolist())),
        "group_mean_absolute_effect": {
            key: float(np.abs(effects[:, indices].sum(axis=1)).mean()) for key, indices in grouped.items()
        },
    }


def _regimes(train, rows, scores):
    name = "floor_72h"
    boundary = float(np.median([row["feature"]["values"][name] for row in train]))
    groups = {"low_background": [], "high_background": [], "normal": [], "degraded": []}
    for i, row in enumerate(rows):
        feature = row["feature"]
        groups["low_background" if feature["values"][name] < boundary else "high_background"].append(i)
        groups[feature["quality"]["state"]].append(i)
    return {
        "training_background_median": boundary,
        "slices": {group: {method: probability_metrics([rows[i]["label"]["y"] for i in indices],
                                                         [scores[method][i] for i in indices])
                           for method in ("selected", "identity", "xrs_persistence")}
                   for group, indices in groups.items()},
    }


def run(output: Path = OUTPUT):
    study = load_study(output)
    protocol, split = study.protocol, study.split
    seed = protocol["seed"]
    train, selection = study.rows("train"), study.rows("selection")
    winner, scores, ablations, timings = selection_experiment(train, selection, seed)
    print(f"Selected {winner} on {len(selection)} validation issues", flush=True)
    refit = train + selection
    fitted = {name: fit_model(name, refit, seed) for name in CANDIDATES}
    for name, feature in (("plus_ewma", "ewma_change"), ("plus_cusum", "upward_cusum")):
        fitted[name] = fit_model("full_logit", refit, seed, columns=CORE + (feature,))
    model = fitted[winner]
    calibration = study.rows("calibration")
    maps = calibration_maps(study, model, calibration)
    decision = study.rows("decision")
    decision_scores = _predictions(fitted, refit, decision, winner, maps)
    mapping, transfer = choose_mapping(outcomes(decision), {name: decision_scores[name] for name in maps})
    decision_scores["selected"] = decision_scores[mapping]
    thresholds = {name: threshold_for(decision, p, protocol["threshold_grid"]) for name, p in decision_scores.items()}
    payload = portable_model(model, refit, mapping, maps[mapping])
    frozen = {"protocol": protocol["protocol"], "split_id": split.split_id, "model": winner,
              "model_sha256": sha256(_json(payload)).hexdigest(),
              "feature_names": list(model.names), "calibration": mapping, "mapping": maps[mapping],
              "thresholds": thresholds, "decision_cutoff_utc": utc_text(split.blocks["decision"].end - timedelta(seconds=1))}
    run_key = sha256(_json(frozen)).hexdigest()[:16]
    run_id = "goes18-research-" + run_key
    _write(output / "frozen-decision.json", _json(frozen))
    print(f"Locked {mapping} and decision thresholds for {run_id}", flush=True)

    # Audit accepts the frozen decision. No audit metrics drive fitting, mapping or thresholds.
    eligible = supported([study.issues[row.issue_id] for row in split.eligible["audit"]])
    scores_all = _predictions(fitted, refit, eligible, winner, maps)
    scores_all["selected"] = scores_all[mapping]
    predictions = {name: dict(zip((r["issue"]["issue_id"] for r in eligible), p, strict=True))
                   for name, p in scores_all.items()}
    comparison = evaluate_development(split, "audit", predictions, reference="climatology", thresholds=thresholds)
    keys = comparison["matched_issue_ids"]
    audit = [study.issues[key] for key in keys]
    by_method = {name: [values[key] for key in keys] for name, values in predictions.items()}
    if keys != tuple(row["issue"]["issue_id"] for row in study.rows("audit")):
        raise ValueError("Method coverage or chronological audit support differs")
    reference_options = ("climatology", "xrs_persistence", "flux_deciles", "released_rate_7d", "full_logit", "identity")
    intervals = [paired(audit, by_method, "selected", ref, protocol, hours)
                 for ref in reference_options for hours in protocol["block_hours"]]
    quiet = quiet_study(audit, by_method, thresholds, study, issuance_rows=eligible, issuance_scores=scores_all)
    primary = quiet[str(protocol["quiet_primary_hours"])]["methods"]["selected"]
    quiet_summary = {key: value for key, value in primary.items()
                     if key not in {"matches", "false_episode_ids", "missed_event_ids", "probability_metrics"}}
    view = development_view(split, "audit", comparison, predictions, run_id=run_id, reliability_method="selected",
                            edges=tuple(protocol["reliability_edges"]), paired_intervals=intervals,
                            quiet_summary=quiet_summary)
    reliability_intervals(view["reliability_bins"], audit, by_method["selected"], protocol)
    view["study"] = {
        "scope": "retrospective", "model": winner, "calibration": mapping, "quiet_proxy_hours": 72,
        "target": "SWPC archived XRA edition, M1.0+ onset in the next 24 hours",
        "audit_start_utc": utc_text(split.blocks["audit"].start), "audit_stop_utc": utc_text(split.blocks["audit"].end),
        "distinct_onsets": study.support("audit")["distinct_onsets"], "threshold": thresholds["selected"],
    }
    dependencies = {lib: version(lib) for lib in ("scikit-learn", "numpy", "scipy", "lightgbm", "xgboost", "netCDF4")}
    results = {
        "run_id": run_id, "dataset": study.dataset, "dependencies": dependencies, "decision": frozen,
        "support": {role: study.support(role) for role in split.roles},
        "selection": scores, "ablations": ablations, "mapping_transfer": transfer,
        "mapping_bins": {name: reliability(outcomes(audit), by_method[name], protocol["reliability_edges"])
                         for name in maps},
        "audit": comparison["methods"], "intervals": intervals, "quiet": quiet,
        "coverage": comparison["coverage"], "regimes": _regimes(refit, audit, by_method),
        "lead_sensitivity": lead_sensitivity(audit, by_method, study.editions),
        "explanation": _explain(model, audit), "shift": shift_summary(refit, audit, model.names),
    }
    predictions_body = b"".join(_json({"issue_id": key, "probabilities": {k: p[key] for k, p in predictions.items()}})
                                 for key in predictions["selected"])
    results["predictions_sha256"] = sha256(predictions_body).hexdigest()
    path, digest, bundle = export_bundle(study, results, model)
    parity = check_parity(study, bundle, predictions["selected"])
    _write(output / "audit-predictions.jsonl", predictions_body)
    _write(output / "results.json", _json(results))
    _write(output / "verification.json", _json(view))
    _write(output / "timings.json", _json(timings))
    _write(output / "artifact.json", _json({
        "manifest": path.as_posix(), "sha256": digest, **parity,
        "predictions_sha256": sha256(predictions_body).hexdigest(), "verification_sha256": sha256(_json(view)).hexdigest(),
    }))
    return study, model, results, view


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        _, _, results, _ = run(args.output)
    print(json.dumps(results["audit"]["selected"], indent=2))


if __name__ == "__main__":
    main()
