# Project scope

## Forecast question

At issue time `t` in UTC, estimate the probability of at least one new full-disk M1.0-or-stronger solar flare in `(t, t + 24h]`. Use observations available by `t`. The event onset determines window membership, and the final reported GOES class determines severity. Forecasts use an hourly issue grid and track unknown outcome coverage. Freeze the label source and cutoffs before evaluation. [Target definition](decisions/0001-forecast-target-and-temporal-validation.md) · [Data audit](DATA_AND_FEATURES.md).

The intended audience is the project team, scientific reviewers, and hackathon judges. HelioGuard is a research and demonstration prototype. CME prediction, geomagnetic forecasting, satellite tracking, hardware, and operational warning delivery are outside its scope.

## Core features

| Feature | Expected behavior |
| --- | --- |
| Live solar monitoring | Display both GOES X-ray bands, observation timestamp, source, and freshness or outage state. |
| Multi-timescale analysis | Compute trailing features for 15-minute, 1-hour, 6-hour, 24-hour, and 72-hour windows with explicit coverage. |
| 24-hour flare probability | Issue a versioned probability with its target window and data-quality status. |
| Configurable risk levels | Map validated probabilities to low, moderate, high, or critical using a versioned threshold policy. |
| Explainable AI | Show the inputs driving a particular model forecast, with direction and the scale being explained. |
| Probability calibration | Measure forecast reliability and report calibrated probabilities when justified on held-out data. |
| Quiet-to-active analysis | Evaluate a predefined quiet-at-issue subset for subsequent strong-flare activity. |
| Historical backtesting | Replay forecast issuance using the data and configurations available at each historical cutoff. |
| Model evaluation | Report Brier score, Brier skill score, TSS, precision, recall, false alarm ratio, false positive rate, and reliability with event counts. |
| Prediction history and alerts | Record issued forecasts and outcomes. Support configured, auditable threshold alerts for the demonstration. |

## Evidence for success

- Run persistence, historical climatology, logistic regression, and a shallow nonlinear candidate on equivalent issue times and labels. Report held-out results, coverage, and uncertainty for each feasible model.
- Demonstrate that the selected system can reproduce a historical forecast and expose its issue time, model, calibration, and threshold versions.
- Display live feed freshness and demonstrate a data outage or degraded state. A forecast probability of zero represents a valid prediction and must be distinguishable from an unavailable forecast.
- Quantify performance for the quiet-at-issue subset, including sample size, event prevalence, and the difference from the reference forecast. Report inconclusive findings when sample support is limited.

Forecast cadence, data freshness limits, calibration method, quiet-period definition, threshold cutoffs, and any numerical performance targets remain open for review or validation.
