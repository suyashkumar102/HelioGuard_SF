"""Development-only probability models. All transformations are fitted on older rows."""

from dataclasses import dataclass
from time import perf_counter

import numpy as np
from scipy.special import expit
from sklearn.linear_model import LogisticRegression

from helioguard.features.temporal import COLUMNS

ALL = tuple(COLUMNS)
CORE = tuple(name for name in ALL if COLUMNS[name][0] != "transition")
HISTORY = tuple(name for name in CORE if COLUMNS[name][0] in {"background", "recent activity"})
CANDIDATES = {
    "history_logit": (HISTORY, .1),
    "core_logit": (CORE, .1),
    "full_logit": (ALL, .1),
    "ridge_logit": (ALL, .01),
    "lightgbm_7": (ALL, None),
    "lightgbm_15": (ALL, None),
    "xgboost_3": (ALL, None),
}


def feature_matrix(rows, names):
    if not names or not set(names) <= set(COLUMNS):
        raise ValueError("Only predefined causal predictors are allowed")
    return np.array([[row["feature"]["values"][name] for name in names] for row in rows], dtype=float)


def outcomes(rows):
    return [row["label"]["y"] for row in rows]


def supported(rows):
    return [row for row in rows if row["feature"]["quality"]["state"] in {"normal", "degraded"}]


@dataclass
class Fitted:
    name: str
    names: tuple[str, ...]
    estimator: object
    medians: np.ndarray
    centers: np.ndarray
    scales: np.ndarray
    fit_seconds: float

    def transform(self, rows):
        x = feature_matrix(rows, self.names)
        return (np.where(np.isnan(x), self.medians, x) - self.centers) / self.scales

    def margin(self, rows):
        x = self.transform(rows)
        if self.name.startswith("lightgbm"):
            return self.estimator.booster_.predict(x, raw_score=True, num_threads=1)
        if self.name.startswith("xgboost"):
            return self.estimator.predict(x, output_margin=True).astype(float)
        return self.estimator.decision_function(x)

    def probabilities(self, rows):
        return expit(self.margin(rows)).tolist()

    def contributions(self, rows):
        x = self.transform(rows)
        if self.name.startswith("lightgbm"):
            importances = self.estimator.booster_.predict(x, pred_contrib=True, num_threads=1)
        elif self.name.startswith("xgboost"):
            from xgboost import DMatrix
            importances = self.estimator.get_booster().predict(DMatrix(x), pred_contribs=True)
        else:
            return x * self.estimator.coef_[0]
        if not np.allclose(importances.sum(axis=1), self.margin(rows), atol=2e-5):
            raise ValueError("Tree contributions do not match raw margins")
        return importances[:, :-1]


def fit_model(name, train, seed, *, columns=None) -> Fitted:
    names, regularization = CANDIDATES[name]
    names = names if columns is None else columns
    if name.startswith("lightgbm"):
        from lightgbm import LGBMClassifier
        estimator = LGBMClassifier(num_leaves=int(name.split("_")[1]), max_depth=4, n_estimators=90,
                                    min_child_samples=120, reg_lambda=3.0, learning_rate=.04, n_jobs=1,
                                    deterministic=True, force_col_wise=True, random_state=seed, verbosity=-1)
    elif name.startswith("xgboost"):
        from xgboost import XGBClassifier
        estimator = XGBClassifier(n_estimators=90, max_depth=3, min_child_weight=24, reg_lambda=3.,
                                  learning_rate=.04, tree_method="hist", n_jobs=1, random_state=seed)
    else:
        penalty = ({"alpha": 1. / regularization} if "alpha" in LogisticRegression().get_params()
                   else {"C": regularization})
        estimator = LogisticRegression(**penalty, solver="lbfgs", max_iter=1000, tol=1e-8)
    t0 = perf_counter()
    x = feature_matrix(train, names)
    if np.isnan(x).all(axis=0).any():
        raise ValueError("A fitted feature has no training support")
    medians = np.nanmedian(x, axis=0)
    x = np.where(np.isnan(x), medians, x)
    centers = x.mean(axis=0)
    scales = x.std(axis=0)
    scales[scales == 0] = 1.
    estimator.fit((x - centers) / scales, outcomes(train))
    return Fitted(name, names, estimator, medians, centers, scales, perf_counter() - t0)


def _smoothed_cells(train_cells, test_cells, y, climatology, prior_hours=24):
    counts = np.bincount(train_cells, minlength=max(test_cells.max(), train_cells.max()) + 1)
    positives = np.bincount(train_cells, weights=y, minlength=len(counts))
    rates = (positives + prior_hours * climatology) / (counts + prior_hours)
    return rates[test_cells].tolist()


def baseline_predictions(train, rows):
    """Fit all rate and conditional probability priors on the same supported training hours."""
    y = np.asarray(outcomes(train))
    p = float(y.mean())
    train_peak = feature_matrix(train, ["peak_24h"])[:, 0]
    test_peak = feature_matrix(rows, ["peak_24h"])[:, 0]
    bins = np.unique(np.quantile(train_peak, np.arange(.1, 1, .1)))
    base = {
        "climatology": [p] * len(rows),
        "xrs_persistence": _smoothed_cells((train_peak >= -5).astype(int), (test_peak >= -5).astype(int), y, p),
        "flux_deciles": _smoothed_cells(np.searchsorted(bins, train_peak), np.searchsorted(bins, test_peak), y, p),
    }
    def last_edition(data):
        return np.asarray([2 if row["strong_onsets_by_released_day"][0] is None
                           else int(row["strong_onsets_by_released_day"][0] > 0) for row in data])
    base["released_day_persistence"] = _smoothed_cells(last_edition(train), last_edition(rows), y, p)
    for days in (7, 27):
        rate = []
        for row in rows:
            counts = [value for value in row["strong_onsets_by_released_day"][:days] if value is not None]
            # Two days' equivalent prior exposure at the training climatology.
            train_rate = -np.log1p(-p)
            daily_rate = (sum(counts) + 2 * train_rate) / (len(counts) + 2)
            rate.append(float(-np.expm1(-daily_rate)))
        base[f"released_rate_{days}d"] = rate
    return base


def select_candidate(scores):
    best = min(CANDIDATES, key=lambda name: scores[name]["brier_score"])
    # Simpler data-only logistic bundles win near ties, in increasing feature count.
    for name in ("history_logit", "core_logit", "ridge_logit", "full_logit"):
        if scores[name]["brier_score"] <= scores[best]["brier_score"] + .002:
            return name
    return best
