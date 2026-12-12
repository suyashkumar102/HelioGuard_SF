# Data acquisition and preprocessing

Use this area for source adapters, local dataset ingestion, validation, timestamp alignment, and missing-data handling. Coordinate observation provenance, quality flags, and when each sample becomes available with the feature and evaluation contributors.

- `xrs.fetch_swpc()` fetches a primary six-hour poll. Set `warm_start=True` for the seven-day response, or `role="secondary"` to inspect the secondary stream. Store the returned raw bytes, SHA-256, URL, and receipt metadata together. The caller schedules and retries fetches.
- `xrs.read_swpc(capture)` and `xrs.read_archive(capture, reconstruction_lag=...)` normalize the two bands. The archive path needs the `data` extra and an explicit reconstruction lag from bucket closure. Use one pinned archive version per satellite and minute.
- `snapshots.build_snapshot(rows, source_manifest_id=...)` deduplicates successive identical measurements and numbers changes by availability. Replay stored captures with their original receipt times to preserve the revision sequence. `snapshot.eligible_observations(cutoff)` selects the latest visible revision for each product, satellite, band and minute. Flagged and missing values retain their state. Measure coverage for each product and satellite independently.

See the [NOAA archive study](../../../docs/GOES_ARCHIVE_DEVELOPMENT.md) for capture provenance, availability limits, and local reproduction commands.

- `events.read_edited_events(capture)` supplies preliminary, receipt-timed XRA history. `labels.read_noaa_composite(capture, catalog_id=...)` supplies the separate catalog used by `labels.build_outcome_label(...)` with explicit verification coverage.
- `records.hourly_issues(...)` constructs a complete development issue grid. `scenarios.apply_scenario(...)` applies fixed dropout, delay, or satellite replacement intervals to a snapshot.

The [archive study](../../../docs/GOES_ARCHIVE_DEVELOPMENT.md) covers the label and feature outputs, robustness scenarios, and remaining scientific gates.
