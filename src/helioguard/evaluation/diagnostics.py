"""Paired uncertainty, regime diagnostics and first-onset verification for development."""

from datetime import timedelta

import numpy as np

from helioguard.data.events import is_m1_plus
from helioguard.models.experiment import outcomes
from .metrics import probability_metrics
from .quiet import ConfirmedWarning, QuietOnset, quiet_episode_report
from .splits import HORIZON, utc
from .verification import paired_brier_interval

HOUR = timedelta(hours=1)


def clocks(rows):
    return [utc(row["issue"]["issued_at_utc"]) for row in rows]


def paired(rows, predictions, left, right, protocol, hours=168):
    interval = paired_brier_interval(clocks(rows), outcomes(rows), predictions[left], predictions[right],
                                     block_hours=hours, draws=protocol["bootstrap_draws"], seed=protocol["seed"])
    if interval is None:
        return None
    return dict(interval, method=left, reference_method=right, metric="brier_score_difference")


def threshold_for(rows, probabilities, grid):
    y = np.asarray(outcomes(rows))
    if len(np.unique(y)) != 2:
        raise ValueError("Threshold selection needs both outcomes")
    p = np.asarray(probabilities)
    return max(grid, key=lambda cut: (float((p[y == 1] >= cut).mean() - (p[y == 0] >= cut).mean()), cut))


def reliability_intervals(bins, rows, probabilities, protocol):
    """Resample whole weeks. Suppress unstable intervals for sparsely supported bins."""
    rng = np.random.default_rng(protocol["seed"])
    weeks = np.array([int(t.timestamp() // (168 * 3600)) for t in clocks(rows)])
    _, block_index = np.unique(weeks, return_inverse=True)
    total = int(block_index.max()) + 1
    sampled = rng.integers(total, size=(protocol["bootstrap_draws"], total))
    y, p = np.asarray(outcomes(rows)), np.asarray(probabilities)
    for item in bins:
        inside = (p >= item["lower"]) & ((p < item["upper"]) | ((p == 1) & (item["upper"] == 1)))
        count = np.bincount(block_index[inside], minlength=total)
        positives = np.bincount(block_index[inside], weights=y[inside], minlength=total)
        item.update(week_count=int(np.count_nonzero(count)), observed_rate_interval=None)
        if item["week_count"] >= 5 and item["n"] >= 30:
            n = count[sampled].sum(axis=1)
            successes = positives[sampled].sum(axis=1)
            rates = successes[n > 0] / n[n > 0]
            if len(rates) >= .95 * len(sampled) and np.ptp(rates) > 0:
                item["observed_rate_interval"] = np.quantile(rates, [.025, .975]).tolist()


def _first_events(editions, hours):
    """Retrospective classification only. No returned field is a model predictor."""
    events = {}
    onsets = []
    duration = timedelta(hours=hours)
    for day in sorted(editions):
        edition = editions[day]
        if not edition["usable"]:
            continue
        for event in sorted(edition["events"], key=lambda e: e["onset_at_utc"]):
            if not is_m1_plus(event["reported_class"]):
                continue
            onset = utc(event["onset_at_utc"])
            complete = all(editions.get((onset - timedelta(days=offset)).date().isoformat(), {}).get("usable")
                           for offset in range(1, hours // 24 + 1))
            if complete and (not onsets or onset - onsets[-1] > duration):
                events[event["event_id"]] = QuietOnset(event["event_id"], onset)
            onsets.append(onset)
    return events


def _confirmed(rows, scores, threshold):
    warnings = []
    start = previous = None
    for row, score in zip(rows, scores, strict=True):
        stamp = utc(row["issue"]["issued_at_utc"])
        cut = threshold[row["issue"]["issue_id"]] if isinstance(threshold, dict) else threshold
        if score < cut:
            start = None
        elif start is None or previous is None or stamp - previous != HOUR:
            start = stamp
        elif stamp == start + HOUR:
            warnings.append(ConfirmedWarning(start.isoformat(), row["issue"]["issue_id"], stamp, stamp, stamp + HORIZON))
        previous = stamp
    return warnings


def quiet_study(rows, predictions, thresholds, study, *, issuance_rows, issuance_scores):
    result = {}
    thresholds_to_test = [key for key in ("xrs_persistence", "core_logit", "full_logit", "plus_cusum",
                                           "plus_ewma", "history_logit", "selected") if key in predictions]
    for hours in study.protocol["quiet_hours"]:
        indices = [i for i, row in enumerate(rows) if row["flux_quiet"][str(hours)] is True]
        eligible = [rows[i] for i in indices]
        keys = {row["issue"]["issue_id"] for row in eligible}
        # Derive warnings on the issued grid before censoring unknown labels.
        issued_indices = [i for i, row in enumerate(issuance_rows) if row["flux_quiet"][str(hours)] is True]
        issued = [issuance_rows[i] for i in issued_indices]
        issued_keys = {row["issue"]["issue_id"] for row in issued}
        confirmed_first = _first_events(study.editions, hours)
        event_ids = {key for row in eligible for key in row["label"]["event_ids"] if key in confirmed_first}
        events = [confirmed_first[key] for key in sorted(event_ids)]
        scores = {method: [predictions[method][i] for i in indices] for method in thresholds_to_test}
        comparisons = {}
        for method, values in scores.items():
            warnings = _confirmed(issued, [issuance_scores[method][i] for i in issued_indices], thresholds[method])
            summaries = quiet_episode_report(events, warnings, eligible_issue_ids=issued_keys, verified_issue_ids=keys,
                                             covered_quiet_days=len(eligible) / 24)
            summaries["probability_metrics"] = probability_metrics(outcomes(eligible), values)
            comparisons[method] = summaries
        result[str(hours)] = {
            "methods": comparisons,
            "unknown_history_hours": sum(row["flux_quiet"][str(hours)] is None for row in rows),
            "confirmed_first_onsets_in_all_supported_horizons": len({
                key for row in rows for key in row["label"]["event_ids"] if key in confirmed_first}),
            "paired_transition_vs_core": paired(eligible, scores, "full_logit", "core_logit", study.protocol),
        }
    return result


def lead_sensitivity(rows, predictions, editions):
    """Exclude ongoing activity and short leads for diagnostics after prediction."""
    keep = {"outside_ongoing": [], "outside_ongoing_lead_1h": [], "outside_ongoing_lead_6h": []}
    for i, stamp in enumerate(clocks(rows)):
        days = [editions.get((stamp + timedelta(days=offset)).date().isoformat()) for offset in (-1, 0, 1)]
        if not all(day and day["usable"] for day in days):
            continue
        events = [e for day in days for e in day["events"]]
        if any(utc(e["onset_at_utc"]) <= stamp <= utc(e["end_at_utc"]) for e in events):
            continue
        keep["outside_ongoing"].append(i)
        future_ids = set(rows[i]["label"]["event_ids"])
        for guard in (1, 6):
            if not any(e["event_id"] in future_ids and utc(e["onset_at_utc"]) <= stamp + guard * HOUR for e in events):
                keep[f"outside_ongoing_lead_{guard}h"].append(i)
    return {key: {name: probability_metrics([rows[i]["label"]["y"] for i in subset], [predictions[name][i] for i in subset])
                  for name in ("selected", "xrs_persistence", "climatology")}
            for key, subset in keep.items()}


def shift_summary(train, audit, names):
    result = {}
    for name in names:
        values = [[row["feature"]["values"][name] for row in rows if row["feature"]["values"][name] is not None]
                  for rows in (train, audit)]
        reference, current = map(np.asarray, values)
        lower, upper = np.quantile(reference, [.01, .99])
        result[name] = {
            "training_p01": float(lower), "training_p99": float(upper),
            "audit_outside_fraction": float(np.mean((current < lower) | (current > upper))) if len(current) else None,
            "audit_missing_fraction": 1 - len(current) / len(audit),
        }
    return result
