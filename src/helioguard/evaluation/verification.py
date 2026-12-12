"""Fixture-ready verification reports and paired block uncertainty."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import floor
from random import Random

from helioguard.evaluation.metrics import probability, reliability
from helioguard.evaluation.splits import TARGET_ID, SplitManifest, utc


def paired_brier_interval(
    issue_times, outcomes, candidate, reference, *, block_hours: int, draws: int, seed: int,
    confidence: float = 0.95,
) -> dict | None:
    """Resample shared, fixed UTC blocks of paired errors with replacement."""
    if block_hours < 24 or draws < 2 or not 0 < confidence < 1:
        raise ValueError("Expected blocks of at least 24 hours, two draws, and valid confidence")
    blocks = defaultdict(list)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    width = timedelta(hours=block_hours)
    for time, y, left, right in zip(issue_times, outcomes, candidate, reference, strict=True):
        if type(y) is not int or y not in (0, 1):
            raise ValueError("Expected verified binary outcomes")
        key = (utc(time) - epoch) // width
        blocks[key].append((probability(left) - y) ** 2 - (probability(right) - y) ** 2)
    if len(blocks) < 2:
        return None
    summaries = [(sum(blocks[key]), len(blocks[key])) for key in sorted(blocks)]
    random = Random(seed)
    samples = []
    for _ in range(draws):
        sampled = random.choices(summaries, k=len(summaries))
        samples.append(sum(total for total, _ in sampled) / sum(n for _, n in sampled))
    ordered = sorted(samples)

    def quantile(q):
        point = q * (len(ordered) - 1)
        index = floor(point)
        return ordered[index] + (ordered[min(index + 1, len(ordered) - 1)] - ordered[index]) * (point - index)

    alpha = (1 - confidence) / 2
    return {
        "estimate": sum(total for total, _ in summaries) / sum(n for _, n in summaries),
        "lower": quantile(alpha), "upper": quantile(1 - alpha), "confidence_level": confidence,
        "resampling_id": f"fixed-utc-{block_hours}h-{draws}draws-seed{seed}", "block_count": len(blocks),
    }


def development_view(
    manifest: SplitManifest, role: str, comparison: dict, predictions: dict, *,
    run_id: str, reliability_method: str, edges: tuple[float, ...],
    paired_intervals: list | None = None, quiet_summary: dict | None = None,
) -> dict:
    """Assemble the v0 research view. Only development roles are exposed here."""
    if role not in ("selection", "calibration", "decision", "audit") or role not in manifest.eligible:
        raise ValueError("Only pre-test evaluation roles are supported")
    outcomes = {row.issue_id: row.outcome for row in manifest.eligible[role]}
    keys = comparison["matched_issue_ids"]
    coverage = comparison["coverage"][reliability_method]
    if (coverage["eligible_count"] != len(outcomes) or len(set(keys)) != len(keys)
            or any(outcomes.get(key) is None for key in keys)):
        raise ValueError("Comparison does not match the development role")
    return {
        "run_id": run_id, "target_id": TARGET_ID, "split_id": manifest.split_id,
        "claim_state": "development", "eligible_count": coverage["eligible_count"],
        "issued_count": coverage["issued_count"], "verified_count": coverage["verified_count"],
        "positive_count": sum(outcomes[key] for key in keys),
        "reference_method": comparison["reference_method"], "reliability_method": reliability_method,
        "methods": comparison["methods"], "paired_intervals": paired_intervals,
        "quiet_summary": quiet_summary,
        "reliability_bins": reliability([outcomes[key] for key in keys],
                                        [predictions[reliability_method][key] for key in keys], edges),
    }
