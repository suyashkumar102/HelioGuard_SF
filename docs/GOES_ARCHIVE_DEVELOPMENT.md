# GOES development data v1

The December 11 recheck reproduced this audit. All 968 verified outcomes inherited the last receipt of the full verification batch, 2026-12-10 17:52:06 UTC. The [retrospective study](../README.md#scientific-evidence) uses separate dated SWPC editions and checks the discrepancy against this archive.

The `goes18-2024q2-development-v1` export covers every hourly issue in April through June 2024 UTC. This is a development-only archive audit. The target is a new M1.0+ onset in `(issued_at, issued_at + 24 hours]`. The export preserves the full time grid and retains unverifiable rows with their reasons.

## Sources and clocks

- The separate v1 locks contain 100 GOES-18 science-quality daily XRS files, the NOAA 2024 composite flare catalog, and 98 SWPC daily Edited Event reports. They pin the exact provider URLs, byte lengths, hashes and receipt clocks. The surrounding XRS days provide warm-up and outcome coverage. [XRS and catalog lock](../configs/data/archive-development-v1.lock.json) · [SWPC report lock](../configs/data/archive-development-v1.bulletins.lock.json) · [NOAA product inventory](https://www.ncei.noaa.gov/cloud-access/space-weather-portal/overview?program=GOES-R)
- The primary feature view makes a closed minute bucket visible after a four-minute lag. The frozen science files were reprocessed and have 2026 archive modification times. The lag is a sensitivity assumption for reconstructed observations. Seven additional 72-hour-lag probes all produced unavailable rows. [NOAA XRS user guide](https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes/goes16/l2/docs/GOES-R_XRS_L2_Data_Users_Guide.pdf)
- The predictor history comes from the separately acquired SWPC reports. Each retained edition is visible only from the later of its header creation time and archive modification time. These clocks describe the saved edition, typically three days after the report date. Earlier versions and complete quiet or persistence coverage are unavailable. [SWPC Edited Event Reports](https://www.swpc.noaa.gov/products/solar-and-geophysical-event-reports)
- A verified horizon requires all 1,441 quality-approved XRS-B minutes from the issue through the right boundary. For a positive, each qualifying composite peak must agree with an XRS-B reading at or above M1.0 within two minutes. For a negative, the composite must have zero qualifying onsets and the window must stay below the threshold. Agreement can share a GOES-18 instrument with the catalog. This coverage gate favors observed conditions and can exclude an ongoing strong event with no new onset. The labels mature at the pinned verification batch's genuine receipt, December 10, 2026 at 17:52:06 UTC.

## Evidence and readiness

| Item | Result |
| --- | ---: |
| Consecutive hourly issues | 2,184 |
| GOES observation rows in the padded inputs | 288,000 |
| Features with usable degraded coverage | 2,059 |
| Features unavailable | 125 |
| Verified labels | 968 |
| Verified positive / negative issue hours | 764 / 204 |
| Distinct M1.0+ onsets supporting verified positives | 199 |
| Unverifiable labels | 1,216 |
| Catalog-positive hours on the full grid | 1,565 |
| Issue hours with visible archived Edited Event entries | 1,579 |
| Verified labels already mature by the end of the development quarter | 0 |

The verified subset has a positive fraction of 78.9%. The catalog indicates at least one positive onset for 71.7% of the complete issue grid in this active quarter. Both are descriptive counts from overlapping windows. The support audit recorded 1,171 incomplete XRS-B horizons, 31 strong-flux horizons without a new strong catalog onset, and 14 catalog peak disagreements. Missingness and a solar-maximum quarter limit generalization across cycles. The four-minute lag also reduces maximum usable coverage in the undelayed 15-minute window to 11 of 15 slots, which keeps the default 80% normal gate out of reach for these reconstructed hourly issues.

**Fit readiness is blocked.** The data support archive playback, feature and label checks, and development protocol work. The input vintage is reconstructed, the verified labels mature after every boundary of the quarter, and the saved event reports do not establish complete as-of coverage. The split, baseline comparison, calibration fit and final test remain pending.

## Reproduce and inspect

From the repository root with Python 3.11+:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[data,test]"
.\.venv\Scripts\python.exe -m helioguard.data.acquire archive
.\.venv\Scripts\python.exe -m helioguard.data.acquire archive --bulletins
.\.venv\Scripts\python.exe -m helioguard.data.archive_development --replay-ledger data/processed/helioguard.sqlite3
```

The two acquire commands restore only exact matches when their published locks are present. Restored bytes inherit the pinned capture metadata. Exporting twice from these inputs gives identical output hashes. Generated files are under `experiments/outputs/archive-development-v1/`. `issues.jsonl` aligns the issue, features, label, verification coverage and event-history references under one `issue_id`. Join `event_history.event_ids` to `as-of-events.jsonl` by `event_id`. The report includes monthly counts, per-source SHA-256 digests, lag probes, and the fitting blockers. Seven archive-prefix probes confirmed that adding future minute rows left the earlier feature record unchanged.

The optional SQLite argument registers an observation-only replay run. Try `goes18-2024q2-development-v1` from `2024-05-09T12:00:00Z` to `2024-05-10T12:00:00Z`. The historical chart and availability table use real archive observations. Forecasts and scored outcomes for that run are empty.

The original E01 reproduction still needs the 10 missing rolling XRS and Edited Event bodies, including `data/raw/e01/primary-warm.json`. The command `python -m helioguard.data.acquire recover` recovered the available exact-match archive inputs and reported the changed live bodies. Those provider downloads were rejected because their current SHA-256 values differ. Exact reproduction requires the original receipts.
