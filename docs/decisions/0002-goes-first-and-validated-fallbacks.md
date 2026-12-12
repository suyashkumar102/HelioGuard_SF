# 0002. GOES-first design and validated fallbacks

**Status** Proposed after Phase 1 research

**Date** 2026-12-07

## Decision

Begin with NOAA GOES observations, an as-of flare-history baseline, and the regularized logistic versus shallow tree comparison. Reuse the Phase 0.5 FastAPI surface. Plan a shared snapshot-based forecast runner with simple local persistence and a repeatable replay. Advance the separately calibrated, simplest successful artifact under the project's natural-prevalence protocol.

## Evidence and options

A history baseline provides a comparison for the forecasting model. The archive/live differences and event-label disagreements warrant feasibility work before adding multimodal complexity. Magnetic region summaries and transition-aware predictors are challengers if matched availability, incremental skill, and usable lead time support them. [Data and features](../DATA_AND_FEATURES.md).

## Promotion and fallback

E01 and E02 establish source, target and parity. E03 through E10 establish model skill, calibration and supported data states. E12 gates the issued records and demonstration. If the tree fails its gate, choose the supported logistic or baseline artifact. If full inputs are unavailable, use only an independently validated reduced-input artifact or return an explicit unavailable forecast. Replay remains a research fallback when historical provenance or live conditions limit results. [Architecture](../ARCHITECTURE.md) · [Experiment plan](../EXPERIMENT_LOG.md).
