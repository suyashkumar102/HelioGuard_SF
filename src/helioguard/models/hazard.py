"""Pooled discrete first-event hazard with a separate intercept per lead interval."""

from dataclasses import dataclass

import numpy as np
from scipy.special import expit
from sklearn.linear_model import LogisticRegression

from .experiment import HISTORY, feature_matrix

NAMES = HISTORY + ("upward_cusum",)


def person_periods(event_leads, observed_hours):
    """Return row, interval and event. No post-event or partially censored negatives."""
    result = []
    for idx, (lead, exposure) in enumerate(zip(event_leads, observed_hours, strict=True)):
        if not 0 <= exposure <= 24 or (lead is not None and not 0 < lead <= exposure):
            raise ValueError("Event outside observable risk interval")
        for j in range(4):
            end = 6 * (j+1)
            if lead is not None and lead <= end:
                result.append((idx, j, 1))
                break
            if exposure < end:
                break
            result.append((idx, j, 0))
    return result


@dataclass
class Hazard:
    medians: np.ndarray
    centers: np.ndarray
    scales: np.ndarray
    weights: np.ndarray
    offsets: np.ndarray

    def predict(self, rows):
        x = feature_matrix(rows, NAMES)
        z = (np.where(np.isnan(x), self.medians, x) - self.centers) / self.scales
        hazards = expit((z @ self.weights)[:, None] + self.offsets)
        return (1 - np.prod(1 - hazards, axis=1)).tolist()

    def parameters(self):
        return {k: v.tolist() for k, v in vars(self).items()}


def fit_hazard(rows, leads, exposures, penalty):
    if len(rows) != len(leads):
        raise ValueError("Unaligned event data")
    periods = person_periods(leads, exposures)
    if {y for i, j, y in periods} != {0, 1} or len({j for i, j, y in periods}) < 4:
        raise ValueError("Insufficient observed risk sets")
    idx, intervals, y = np.array(periods).T
    x = feature_matrix(rows, NAMES)
    x_fit = x[np.unique(idx)]
    medians = np.nanmedian(x_fit, axis=0)
    x_fit = np.where(np.isnan(x_fit), medians, x_fit)
    centers, scales = x_fit.mean(axis=0), x_fit.std(axis=0)
    scales[scales == 0] = 1
    z = (np.where(np.isnan(x), medians, x) - centers) / scales
    design = np.column_stack((z[idx], np.eye(4)[intervals]))
    params = {"alpha": 1 / penalty} if "alpha" in LogisticRegression().get_params() else {"C": penalty}
    model = LogisticRegression(**params, solver="lbfgs", max_iter=1000, tol=1e-8).fit(design, y)
    return Hazard(medians, centers, scales, model.coef_[0, :-4], model.coef_[0, -4:] + model.intercept_[0])
