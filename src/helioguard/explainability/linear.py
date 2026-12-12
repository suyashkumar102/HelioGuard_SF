"""Exact contributions in the model's uncalibrated log-odds scale."""

from math import fsum


def linear_explanation(intercept, coefficients, transformed, feature_groups):
    contributions = {}
    for weight, feature, group in zip(coefficients, transformed, feature_groups, strict=True):
        contributions.setdefault(group, []).append(weight * feature)
    terms = [{"feature_group": group, "value": fsum(values)}
             for group, values in contributions.items()]
    return {
        "scale": "log_odds",
        "base_value": intercept,
        "output_value": fsum([intercept, *[term["value"] for term in terms]]),
        "contributions": terms,
    }
