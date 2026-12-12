"""Small monotone sigmoid calibrator with explicit chronological fit inputs."""

from dataclasses import dataclass
from datetime import datetime
from math import exp, isfinite

from helioguard.evaluation.splits import SplitManifest, utc


def sigmoid(value: float) -> float:
    if value >= 0:
        return 1 / (1 + exp(-value))
    exponent = exp(value)
    return exponent / (1 + exponent)


@dataclass(frozen=True)
class CalibrationScore:
    issue_id: str
    bundle_id: str
    training_cutoff: datetime
    margin: float


@dataclass(frozen=True)
class SigmoidMap:
    slope: float
    intercept: float

    def predict(self, margin: float) -> float:
        return sigmoid(self.slope * margin + self.intercept)


def fit_sigmoid(
    manifest: SplitManifest, scores: list[CalibrationScore], *,
    bundle_id: str, training_cutoff: datetime, ridge: float = 1e-3,
) -> SigmoidMap:
    """Fit one base bundle's held-out scores. Transfer validation is a separate step."""
    cutoff = utc(training_cutoff)
    if not isfinite(ridge) or ridge <= 0 or cutoff > manifest.blocks["calibration"].start:
        raise ValueError("Require positive regularization and a base model frozen before calibration")
    rows = {row.issue_id: row for row in manifest.roles["calibration"]}
    used = set()
    margins, outcomes = [], []
    for score in scores:
        row = rows.get(score.issue_id)
        if (row is None or score.issue_id in used or score.bundle_id != bundle_id
                or utc(score.training_cutoff) != cutoff
                or cutoff > row.input_cutoff or not isfinite(score.margin)):
            raise ValueError("Calibration scores must be unique, independent, and from one frozen bundle")
        used.add(score.issue_id)
        margins.append(score.margin)
        outcomes.append(row.outcome)
    if set(outcomes) != {0, 1}:
        raise ValueError("Calibration requires both classes")
    scale = max(1.0, max(map(abs, margins)))
    x = [margin / scale for margin in margins]
    n = len(x)

    # The intercept root matches the observed rate at a fixed slope. Profiling it
    # leaves a convex one-dimensional objective, with slope constrained to >= 0.
    def profile(slope):
        low, high = -slope - 40, slope + 40
        for _ in range(54):
            mid = (low + high) / 2
            residual = sum(sigmoid(slope * v + mid) - y for v, y in zip(x, outcomes))
            if residual > 0:
                high = mid
            else:
                low = mid
        intercept = (low + high) / 2
        derivative = sum(v * (sigmoid(slope * v + intercept) - y)
                         for v, y in zip(x, outcomes)) / n + ridge * slope
        return intercept, derivative

    intercept, derivative = profile(0)
    if derivative >= 0:
        return SigmoidMap(0, intercept)
    low, high = 0.0, 1.0
    while profile(high)[1] < 0:
        high *= 2
        if not isfinite(high):
            raise ValueError("Unable to bracket the calibration fit")
    for _ in range(54):
        slope = (low + high) / 2
        if profile(slope)[1] > 0:
            high = slope
        else:
            low = slope
    slope = (low + high) / 2
    return SigmoidMap(slope / scale, profile(slope)[0])
