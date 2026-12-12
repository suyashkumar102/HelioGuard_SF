# 0001. Forecast target and temporal validation

**Status** Phase 1 recommendation, pending data feasibility

**Date** 2026-12-07

## Context

The prototype needs a target that can be explained in the dashboard, reconstructed consistently from historical event records, and verified with inputs available at forecast issuance. Candidate label sources may group events using different times or window boundaries.

## Proposal

Issue a full-disk probability that at least one flare starts in `(t, t + 24h]` UTC and ultimately reaches M1.0 or stronger. Use catalog start time for window membership and final reported class to determine severity. Treat insufficiently observed outcome windows according to a documented verification coverage policy.

Build every feature from samples available by issue time. Start development with an hourly UTC grid and purge label windows or unmatured outcomes at the next fit or evaluation boundary. Historical observations preceding a split can still supply causal context for a later issue time. Anchor live verification to actual issuance and keep reconstructed archive availability explicit.

## Alternatives and trade-offs

- Use peak time for event membership if the selected catalog provides a more stable peak timestamp. A flare underway at issue time could then qualify, changing the meaning of the probability.
- Use chronological blocks or expanding-window development folds based on event counts and the amount of data reliably available. Preserve a final chronological test in either case.

## Evidence needed to accept

Check representative NOAA events, including boundary starts and flares underway at issuance. Establish catalogue completeness, timestamp definitions, availability assumptions, issue cadence, and exact date ranges before training. [Forecast target](../DATA_AND_FEATURES.md#b-forecast-target).
