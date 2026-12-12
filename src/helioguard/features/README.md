# Temporal features

Use this area for causal features derived from validated observations available at forecast issue time. The initial window lengths live in [shared settings](../config.py). Window statistics, gap handling, and feature representations follow the data audit.

`build_issue_features(snapshot, issue_context, feature_spec)` is the shared live/replay entry point. Load [the ordered development spec](../../../configs/data/feature-v0.json) with `FeatureSpec.model_validate_json` and export a row with `model_dump(mode="json")`. Coverage includes missing and flagged minutes. Statistics use available, closed, unflagged positive samples from one source segment. The [data and feature specification](../../../docs/DATA_AND_FEATURES.md) describes the candidate quality gates and reproducible evidence.
