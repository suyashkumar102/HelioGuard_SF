"""Locked rolling-origin experiments. No promotion, network or operational writes."""

from argparse import ArgumentParser
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from threadpoolctl import threadpool_limits

from helioguard.models.experiment import baseline_predictions, fit_model, outcomes, supported
from .campaign import calibrate, calibration_maps, choose_mapping
from .development import (PIN, allowed, check_files, digest, forward_fold, issue_key, protocol,
                          read_baseline, support_gate, write_json)
from .diagnostics import clocks, reliability_intervals
from .metrics import probability_metrics, reliability
from .splits import utc_text

ROOT = Path("experiments/outputs/p4-forward-v1")
INCUMBENT = "history_logit.sigmoid"


def report(rows, scores, cfg, *, bins=False):
    y = outcomes(rows)
    if len({issue_key(r) for r in rows}) != len(y):
        raise ValueError("Duplicate issue in comparison")
    metrics = {key: probability_metrics(y, p) for key, p in scores.items()}
    reference = metrics["climatology"]["brier_score"]
    for name, m in metrics.items():
        if m["positive_count"] in (0, len(y)):
            m["average_precision"] = m["roc_auc"] = None
        m["bss_vs_fit_climatology"] = 1 - m["brier_score"] / reference if reference else None
        if bins and rows:
            table = reliability(y, scores[name], [v / 10 for v in range(11)])
            reliability_intervals(table, rows, scores[name], dict(seed=cfg["seed"],
                                  bootstrap_draws=cfg["uncertainty"]["draws"]))
            m["bins"] = table
    return metrics


def block_differences(rows, scores, cfg, reference=INCUMBENT):
    """One common block draw per replicate across methods. Gaps retain UTC spacing."""
    hours = np.array([int(t.timestamp() // 3600) for t in clocks(rows)])
    if not len(hours) or np.any(np.diff(hours) <= 0):
        raise ValueError("Require nonempty ordered distinct issue hours")
    y = np.asarray(outcomes(rows))
    base = np.square(np.asarray(scores[reference]) - y)
    uncertainty = cfg["uncertainty"]
    results = {}
    for width in uncertainty["hours"]:
        for origin in uncertainty["origin_fraction"]:
            offset = int(width * origin)
            _, idx, counts = np.unique((hours - offset) // width, return_inverse=True, return_counts=True)
            n = len(counts)
            rng = np.random.default_rng(cfg["seed"])
            draws = rng.integers(n, size=(uncertainty["draws"], n))
            mass = counts[draws].sum(axis=1)
            table = {}
            for method, p in scores.items():
                diff = np.square(np.asarray(p) - y) - base
                totals = np.bincount(idx, weights=diff)
                interval = None
                if n >= uncertainty["minimum_blocks"]:
                    interval = np.quantile(totals[draws].sum(axis=1) / mass, [.025, .975]).tolist()
                table[method] = dict(delta=float(diff.mean()), interval=interval)
            results[f"{width}h+{offset}"] = dict(blocks=n, method_minus_reference=table)
    return results


def summarize(rows, scores, high, cfg):
    if len(rows) != len(high):
        raise ValueError("Background mask mismatch")
    groups = {}
    for group in ("high_background", "low_background", "normal", "degraded"):
        indices = [i for i, row in enumerate(rows) if
                   (("high_background" if high[i] else "low_background") == group
                    or row["feature"]["quality"]["state"] == group)]
        subset = [rows[i] for i in indices]
        subset_p = {k: [values[i] for i in indices] for k, values in scores.items()}
        groups[group] = {"metrics": report(subset, subset_p, cfg),
                         "onsets": len({e for r in subset for e in r["label"]["event_ids"]}),
                         "paired": block_differences(subset, subset_p, cfg) if indices else {}}
    return dict(metrics=report(rows, scores, cfg, bins=True), regimes=groups,
                paired=block_differences(rows, scores, cfg),
                onsets=len({e for r in rows for e in r["label"]["event_ids"]}))


def select(scores, tolerance):
    best = min(scores, key=lambda k: scores[k]["brier_score"])
    for name in ("history_logit", "full_logit"):
        if scores[name]["brier_score"] <= scores[best]["brier_score"] + tolerance:
            return name
    return best


def save_estimator(folder, model, maps):
    """Research-only native weights and JSON transforms. No executable pickle."""
    path = folder / (model.name + ".json")
    record = {"scope": "development_only", "features": list(model.names), "medians": model.medians.tolist(),
              "centers": model.centers.tolist(), "scales": model.scales.tolist(), "maps": maps}
    if model.name == "lightgbm_7":
        model.estimator.booster_.save_model(str(path.with_suffix(".txt")))
    elif model.name == "xgboost_3":
        model.estimator.save_model(path.with_suffix(".ubj"))
    else:
        record.update(intercept=float(model.estimator.intercept_[0]), weights=model.estimator.coef_[0].tolist())
    write_json(path, record)


def reload_check(folder, model, rows, predictions):
    from helioguard.models.experiment import feature_matrix

    path = folder / (model.name + ".json")
    record = json.loads(path.read_bytes())
    if tuple(record["features"]) != model.names:
        raise ValueError("Changed predictor ordering")
    x = feature_matrix(rows, record["features"])
    z = (np.where(np.isnan(x), record["medians"], x) - record["centers"]) / record["scales"]
    if model.name == "lightgbm_7":
        from lightgbm import Booster
        margins = Booster(model_file=str(path.with_suffix(".txt"))).predict(z, raw_score=True, num_threads=1)
    elif model.name == "xgboost_3":
        from xgboost import XGBClassifier
        reloaded = XGBClassifier(n_jobs=1)
        reloaded.load_model(path.with_suffix(".ubj"))
        margins = reloaded.predict(z, output_margin=True).astype(float)
    else:
        margins = record["intercept"] + z @ np.asarray(record["weights"])
        np.testing.assert_allclose(model.contributions(rows).sum(axis=1) + record["intercept"],
                                   margins, rtol=0, atol=1e-10)
    np.testing.assert_allclose(margins, model.margin(rows), rtol=0, atol=1e-10)
    loaded = calibrate(margins, record["maps"])
    errors = {k: float(np.max(np.abs(np.subtract(v, predictions[k])))) for k, v in loaded.items()}
    if max(errors.values()) > 1e-9:
        raise ValueError("Calibration reload mismatch")
    return errors


def split_inputs(fold, role):
    eligible = [fold.issues[item.issue_id] for item in fold.split.eligible[role]]
    issued = supported(eligible)
    target = fold.rows(role)
    matched = {issue_key(row) for row in target}
    keep = [i for i, row in enumerate(issued) if issue_key(row) in matched]
    if [issue_key(issued[i]) for i in keep] != [issue_key(r) for r in target]:
        raise ValueError("Unequal comparison support")
    return eligible, issued, target, keep


def export_stream(path, eligible, issued, preds, model, fold):
    """Include attempted slots and unscored issues for B4. Never serialize future truth."""
    effects = model.contributions(issued)
    position = {issue_key(r): i for i, r in enumerate(issued)}
    with path.open("x", encoding="utf-8", newline="\n") as f:
        for row in eligible:
            key = issue_key(row)
            allowed(key)
            i = position.get(key)
            rec = dict(issue_id=key, quality=row["feature"]["quality"]["state"],
                       input_cutoff_utc=row["issue"]["input_cutoff_utc"],
                       available_through_utc=row["available_through_utc"],
                       snapshot_id=row["feature"]["snapshot_id"], fold=fold,
                       probabilities=None, raw_log_odds_effects=None)
            if i is not None:
                rec.update(probabilities={name: p[i] for name, p in preds.items()},
                           raw_log_odds_effects=dict(zip(model.names, effects[i].tolist(), strict=True)))
            f.write(json.dumps(rec, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")


def run_fold(fold, folder, cfg):
    support_gate(fold)
    folder.mkdir()
    train, selection, calibration = (fold.rows(k) for k in ("train", "selection", "calibration"))
    fit = train + selection
    seed = cfg["seed"]
    selection_scores, models, timings = {}, {}, {}
    for key in cfg["models"]:
        initial = fit_model(key, train, seed)
        selection_scores[key] = probability_metrics(outcomes(selection), initial.probabilities(selection))
    chosen = select(selection_scores, cfg["simplicity_brier"])
    for key in cfg["models"]:
        model = fit_model(key, fit, seed)
        t0 = perf_counter()
        maps = calibration_maps(fold, model, calibration)
        timings[key] = dict(refit=model.fit_seconds, calibration=perf_counter() - t0)
        models[key] = model, maps
        save_estimator(folder, model, maps)
    background = float(np.median([row["feature"]["values"]["floor_72h"] for row in fit]))
    choices, parity, coverage = {}, {}, {}
    for role in ("decision", "audit"):
        eligible, issued, matched, keep = split_inputs(fold, role)
        coverage[role] = dict(attempts=len(eligible), issued=len(issued), matched=len(keep))
        preds = baseline_predictions(fit, issued)
        for key, (model, maps) in models.items():
            t0 = perf_counter()
            mapped = calibrate(model.margin(issued), maps)
            timings[key][role + "_seconds"] = perf_counter() - t0
            if role == "decision":
                choice, losses = choose_mapping(outcomes(matched), {m: [p[i] for i in keep] for m, p in mapped.items()})
                choices[key] = dict(mapping=choice, decision_scores=losses)
            else:
                parity[key] = reload_check(folder, model, issued, mapped)
            for method, p in mapped.items():
                preds[key + "." + method] = p
            preds[key + ".decision"] = mapped[choices[key]["mapping"]]
        preds["selection_policy"] = preds[chosen + ".decision"]
        if role == "decision":
            write_json(folder / "frozen.json", dict(protocol=PIN, fold=folder.name, model=chosen,
                       split=fold.split.split_id, selection=selection_scores, choices=choices,
                       background_median=background, cutoffs={k: utc_text(v.end) for k, v in fold.split.blocks.items()
                                                              if k != "final_test"}))
        export_stream(folder / (role + ".jsonl"), eligible, issued, preds, models["history_logit"][0], folder.name)
    scored = {k: [p[i] for i in keep] for k, p in preds.items()}
    high = [r["feature"]["values"]["floor_72h"] >= background for r in matched]
    result = summarize(matched, scored, high, cfg)
    result.update(coverage=coverage, reload_error=parity, support={k: fold.support(k) for k in cfg["roles"]})
    write_json(folder / "results.json", result)
    write_json(folder / "timing.json", timings)
    return matched, scored, high, result


def decision(results, pooled, cfg):
    """Only a research challenge. New independent evidence would still be required."""
    base = pooled["metrics"][INCUMBENT]
    review = {}
    for method in ["selection_policy", *(k + ".decision" for k in cfg["models"])]:
        metric = pooled["metrics"][method]
        wins = sum(r["metrics"][method]["brier_score"] < r["metrics"][INCUMBENT]["brier_score"]
                   for r in results)
        intervals = [a["method_minus_reference"][method]["interval"] for a in pooled["paired"].values()]
        qualifies = (len(results) == len(cfg["folds"]) and wins >= 3
                     and metric["brier_score"] < base["brier_score"] - cfg["simplicity_brier"]
                     and metric["log_loss"] < base["log_loss"]
                     and all(ci is not None and ci[1] < 0 for ci in intervals))
        review[method] = dict(winning_quarters=wins, merits_independent_confirmation=qualifies)
    return review


def run(name):
    if not name.isalnum() or len(name) > 40:
        raise ValueError("Use a new alphanumeric run name")
    cfg = protocol()
    source, _, _, baseline = read_baseline()
    out = ROOT / name
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "protocol.json", cfg)
    write_json(out / "baseline.json", baseline)
    pooled, flags, results, scores, skipped = [], [], [], {}, {}
    for dates in cfg["folds"]:
        fold = forward_fold(source, dates)
        try:
            support_gate(fold)
        except ValueError as error:
            skipped[dates[-2]] = str(error)
            continue
        print("Forward quarter", dates[-2], flush=True)
        rows, predictions, high, result = run_fold(fold, out / dates[-2], cfg)
        if results and set(scores) != predictions.keys():
            # An unsupported isotonic fit in any fold removes that comparator from pooled results.
            scores = {k: v for k, v in scores.items() if k in predictions}
        for key, pred in predictions.items():
            if not results or key in scores:
                scores.setdefault(key, []).extend(pred)
        results.append(result)
        flags.extend(high)
        pooled.extend(rows)
    if not pooled:
        raise ValueError("No sufficiently supported fold")
    summary = summarize(pooled, scores, flags, cfg)
    summary.update(challenge=decision(results, summary, cfg), skipped=skipped,
                   reference=INCUMBENT, scope="previously examined development only")
    write_json(out / "pooled.json", summary)
    check_files(cfg["source_sha256"])
    files = {p.relative_to(out).as_posix(): digest(p) for p in sorted(out.rglob("*")) if p.is_file()}
    write_json(out / "manifest.json", dict(protocol=PIN, files=files, scope="development_only",
               libraries={p: version(p) for p in ("numpy", "scipy", "scikit-learn", "lightgbm", "xgboost")}))
    print(out, digest(out / "manifest.json"), summary["challenge"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    with threadpool_limits(limits=1):
        run(parser.parse_args().run_id)
