"""Same-support probability scoring with explicit whole-grid coverage."""

from bisect import bisect_right
from collections import Counter
from collections.abc import Mapping, Sequence
from math import isfinite, log, log1p

from helioguard.evaluation.splits import SplitManifest


def probability(value: float) -> float:
    if type(value) not in (float, int) or not isfinite(value) or not 0 <= value <= 1:
        raise ValueError("Expected a finite probability in [0, 1]")
    return float(value)


def ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


def probability_metrics(outcomes: Sequence[int], scores: Sequence[float], *,
                        threshold: float | None = None) -> dict:
    if any(type(y) is not int or y not in (0, 1) for y in outcomes):
        raise ValueError("Expected verified binary outcomes")
    pairs = list(zip(outcomes, map(probability, scores), strict=True))
    positive = sum(outcomes)
    negative = len(outcomes) - positive
    brier = ratio(sum((p - y) ** 2 for y, p in pairs), len(pairs))
    epsilon = 1e-15
    log_loss = ratio(-sum(log(max(epsilon, p)) if y else log1p(-min(1 - epsilon, p))
                          for y, p in pairs), len(pairs))

    positives_by_score, totals = Counter(), Counter()
    for y, p in pairs:
        positives_by_score[p] += y
        totals[p] += 1
    seen_positive, seen_total, ap_numerator, auc_numerator = 0, 0, 0.0, 0.0
    for p in sorted(totals, reverse=True):
        count, count_positive = totals[p], positives_by_score[p]
        seen_positive += count_positive
        seen_total += count
        count_negative = count - count_positive
        ap_numerator += count_positive * seen_positive / seen_total
        auc_numerator += count_negative * (seen_positive - count_positive / 2)
    result = {
        "support_count": len(pairs), "positive_count": positive,
        "prevalence": ratio(positive, len(pairs)), "brier_score": brier, "log_loss": log_loss,
        "average_precision": ratio(ap_numerator, positive),
        "roc_auc": ratio(auc_numerator, positive * negative),
        "true_skill_statistic": None, "precision": None, "recall": None,
        "false_positive_rate": None, "false_alarm_ratio": None, "confusion": None,
    }
    if threshold is not None:
        threshold = probability(threshold)
        tp = sum(y == 1 and p >= threshold for y, p in pairs)
        fp = sum(y == 0 and p >= threshold for y, p in pairs)
        recall, fpr = ratio(tp, positive), ratio(fp, negative)
        result.update(
            precision=ratio(tp, tp + fp), recall=recall, false_positive_rate=fpr,
            false_alarm_ratio=ratio(fp, tp + fp),
            true_skill_statistic=recall - fpr if recall is not None and fpr is not None else None,
            confusion={"tp": tp, "fp": fp, "tn": negative - fp, "fn": positive - tp},
        )
    return result


def reliability(outcomes: Sequence[int], scores: Sequence[float], edges: Sequence[float]) -> list[dict]:
    edges = tuple(map(probability, edges))
    if len(edges) < 2 or edges[0] != 0 or edges[-1] != 1 or any(
        right <= left for left, right in zip(edges, edges[1:])
    ):
        raise ValueError("Reliability edges must increase from zero to one")
    bins = [[] for _ in edges[1:]]
    for y, p in zip(outcomes, map(probability, scores), strict=True):
        if type(y) is not int or y not in (0, 1):
            raise ValueError("Expected verified binary outcomes")
        bins[min(bisect_right(edges, p) - 1, len(bins) - 1)].append((y, p))
    return [
        {"lower": left, "upper": right, "n": len(rows),
         "mean_probability": ratio(sum(p for _, p in rows), len(rows)),
         "observed_rate": ratio(sum(y for y, _ in rows), len(rows))}
        for left, right, rows in zip(edges[:-1], edges[1:], bins, strict=True)
    ]


def compare(
    eligible_outcomes: Mapping[str, int | None],
    predictions: Mapping[str, Mapping[str, float | None]],
    *,
    reference: str,
    thresholds: Mapping[str, float] | None = None,
    unavailable_reasons: Mapping[str, Mapping[str, str]] | None = None,
) -> dict:
    """Compare on the shared issued/verified intersection and expose per-method coverage."""
    if reference not in predictions:
        raise ValueError("Reference method is missing")
    coverage = {}
    shared = set(eligible_outcomes)
    verified = {key for key, value in eligible_outcomes.items() if value is not None}
    if any(type(eligible_outcomes[key]) is not int or eligible_outcomes[key] not in (0, 1)
           for key in verified):
        raise ValueError("Expected binary or unavailable outcomes")
    for method, scores in predictions.items():
        if set(scores) - set(eligible_outcomes):
            raise ValueError(f"Unexpected issue keys for {method}")
        issued = {key for key, p in scores.items() if p is not None}
        for key in issued:
            probability(scores[key])
        reasons = (unavailable_reasons or {}).get(method, {})
        unavailable = Counter(reasons.get(key, "abstained" if key in scores else "not_issued")
                              for key in eligible_outcomes if key not in issued)
        coverage[method] = {
            "eligible_count": len(eligible_outcomes), "issued_count": len(issued),
            "verified_count": len(issued & verified), "unavailable": dict(unavailable),
        }
        shared &= issued & verified
    keys = tuple(sorted(shared))
    y = [eligible_outcomes[key] for key in keys]
    methods = {
        method: probability_metrics(y, [scores[key] for key in keys],
                                    threshold=(thresholds or {}).get(method))
        for method, scores in predictions.items()
    }
    denominator = methods[reference]["brier_score"]
    for result in methods.values():
        result["brier_skill_vs_reference"] = 1 - result["brier_score"] / denominator if denominator else None
    return {"matched_issue_ids": keys, "coverage": coverage, "methods": methods,
            "reference_method": reference}


def evaluate_development(manifest: SplitManifest, role: str, predictions: Mapping, **options) -> dict:
    if role not in ("selection", "calibration", "decision", "audit") or role not in manifest.eligible:
        raise ValueError("Only pre-test evaluation roles are supported")
    outcomes = {row.issue_id: row.outcome for row in manifest.eligible[role]}
    return compare(outcomes, predictions, **options)
