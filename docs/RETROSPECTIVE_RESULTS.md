# Phase 3 · GOES-18 retrospective forecasting

**December 11, 2026 · `goes18-research-4e5f108087050724`**

The selected model reduced Brier score from 0.21115 for XRS persistence to **0.18098** on 3,383 matched hours. First-onset warning after prolonged quiet remains unresolved. This retrospective run supports historical replay. Prospective skill and final scoring remain separate. [Protocol](decisions/0003-edition-hindcast.md)

## What was knowable

The original E01 locks still match 21 of 31 captures. Ten rolling bodies changed, including `primary-warm.json`. A fresh Q2 2024 export reproduced the two earlier hashes, 2,184 hours, 968 verified outcomes (764 positive, 204 negative), 199 distinct onsets and zero labels mature by July 1. The exporter used the latest receipt of the entire verification batch, 2026-12-10 17:52:06 UTC, for every label. That conservative coupling and missing historical composite versions explain the blocker. Moving the fit date to 2026 would only support later forecasts. [Original audit](GOES_ARCHIVE_DEVELOPMENT.md)

The new study uses a separately versioned research endpoint. Count at least one XRA flare **starting in (issue, issue + 24 h]** with class M1.0 or stronger in a preserved SWPC report. An earlier onset peaking inside the horizon is excluded. SuryaBench labels and the later reconciled composite have different construction or availability. [Target decision](decisions/0001-forecast-target-and-temporal-validation.md)

- **Inputs.** Four annual NOAA GOES-18 operational XRS files supply one-minute samples. The model sees only screened, closed buckets with a four-minute assumed delivery lag. Provider files retrieved in 2026 cannot prove the original arrival sequence. Archive retrieval is recorded separately. [Operational files](../configs/data/operational-editions-v1.lock.json) · [NOAA XRS guide](https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes/goes16/l2/docs/GOES-R_XRS_L2_Data_Users_Guide.pdf)
- **Event reports.** Onset determines membership. A preserved edition records a later reported class. Initial report and intermediate correction clocks are generally unknown. Use the latest of header creation, archive modification and midnight UTC four days after the report date. Require both days touched by the horizon and complete, unambiguous XRA rows. Missing or empty reports cannot establish a negative. Of 1,278 editions, 1,255 qualified. [Edition lock](../configs/data/operational-editions-v1.bulletins.lock.json) · [SWPC revision schedule](https://www.spaceweather.gov/products/solar-and-geophysical-event-reports)
- **Availability.** A label matures after the horizon closes and both editions are available under this reconstruction. Training uses only labels mature strictly before its cutoff. Delayed history spans D−4 through D−30 with unknown days retained. The selected predictors use only measured flux. A real-time trailing 24 h catalog history is unavailable.

## Chronological support

The 28,896-hour grid contains 27,816 edition labels with 1,678 distinct onsets and 1,080 unresolved horizons. Input quality was normal for 15,252 hours, degraded for 11,974 and unavailable for 1,670. Require the horizon end plus 73 hours to precede each boundary. Retain natural prevalence without oversampling. Each comparison uses the same quality-supported, mature hours within its role. [Pinned split rules](../configs/science/phase3-v1.json)

| Role, UTC start through exclusive stop | Grid | Matched | Positive | Onsets | Onset days |
| --- | ---: | ---: | ---: | ---: | ---: |
| Train · 2022-09-15 to 2024-01-01 | 11,352 | 10,170 | 4,500 | 421 | 192 |
| Selection · to 2024-09-01 | 5,856 | 4,956 | 3,482 | 542 | 150 |
| Calibration · to 2025-03-01 | 4,344 | 3,884 | 2,630 | 410 | 118 |
| Decision · to 2025-08-01 | 3,672 | 3,407 | 1,138 | 104 | 50 |
| Development audit · to 2026-01-01 | 3,672 | 3,383 | 1,467 | 151 | 67 |

H1 2026 is sealed with 4,344 calendar IDs only. The audit had 3,575 eligible attempts, 3,406 issued probabilities and 3,552 mature labels. Their intersection gives 3,383 scores at 43.36% prevalence. The positive hours form 20 clusters using a 24 h gap. Even distinct onsets may share an active region.

## Model and calibration choice

Fit medians and standardization on older training rows. Select by Brier score with a 0.002 tolerance for a simpler logistic model. Refit on train and selection, then fit calibration only on the next block. The equal-weight full logistic and LightGBM blend scored 0.14898 in selection. The best individual model scored 0.14600. The nine-feature model qualified at 0.14797.

| Method | Selection Brier | Audit Brier | Audit log loss |
| --- | ---: | ---: | ---: |
| Training climatology | 0.27661 | 0.25444 | 0.70204 |
| Last released day persistence | 0.25844 | 0.25740 | 0.70845 |
| Released 7 / 27 day Poisson rates | 0.22128 / 0.20076 | 0.38435 / 0.32702 | 1.05918 / 0.86560 |
| Smoothed 24 h XRS persistence | 0.21196 | 0.21115 | 0.61365 |
| Conditional 24 h peak deciles | 0.19426 | 0.20243 | 0.59012 |
| LightGBM, 7 / 15 leaves | 0.15477 / 0.15702 | 0.18425 / 0.18798 | 0.54925 / 0.55809 |
| XGBoost, depth 3 | 0.15543 | 0.18396 | 0.54814 |
| Full / stronger-penalty logistic | 0.14600 / 0.14645 | 0.18091 / 0.18093 | 0.54572 / 0.54541 |
| Nine-feature logistic, raw | 0.14797 | 0.18131 | 0.54642 |
| **Nine-feature logistic, sigmoid** | fitted later | **0.18098** | **0.54214** |

The compact model uses median 6 h flux, 24/72 h background floors, 1/6/24/72 h peaks and 24/72 h M-threshold excursion counts. In the 23-feature model, limiting windows to 1/6/24 h increased selection Brier by 0.01662/0.00670/0.00192. Removing recent activity, transitions or the channel ratio cost 0.00486, 0.00112 and 0.00089 respectively. One local single-thread run took 0.052 s to fit and 0.010 s to score 4,956 rows, excluding feature construction. LightGBM-7 and XGBoost took 0.226 s and 0.810 s to fit.

On the **decision** block, raw Brier/log loss was 0.19836/0.57902, sigmoid 0.19596/0.57426 and isotonic 0.21766/1.16909. Freeze sigmoid with slope 0.82817 and intercept −0.13444 on raw log odds. Maximizing decision TSS on the fixed grid gave 0.35. This research cut has no live advisory authority.

## Audit findings and limits

- Brier skill vs training climatology **0.28874**, average precision 0.71463, ROC AUC 0.79826 and TSS 0.48521. At the frozen cut, TP/FP/TN/FN were 1,247/699/1,217/220, precision 0.64080, recall 0.85003, false alarm ratio 0.35920 and false positive rate 0.36482.
- Paired Brier differences use 2,000 whole-block draws at 4, 7 and 27 days. For 22 weekly blocks, selected minus persistence was −0.03017 (95% interval −0.05215 to −0.00588) and minus deciles −0.02145 (−0.04197 to −0.00063). Differences vs full logistic +0.00006 (−0.00484 to +0.00509) and vs raw −0.00034 (−0.00481 to +0.00420) leave the relative benefit uncertain.
- In the 40–50% bin, 403 hours averaged 45.3% forecast and 58.1% observed (weekly interval 44.6–72.0%). Intervals describe historical frequency. Low/high background Brier was 0.13993/0.23542. After excluding ongoing events and any qualifying onset within six hours, 2,429 hours scored 0.18371 vs 0.21552 persistence. This is a retrospective diagnostic.
- Mean absolute grouped effects were 0.821 background and 0.558 recent activity. Signed effects add to raw log odds relative to the fitted mean before sigmoid mapping. Correlation limits physical interpretation. Replay shows freshness, band completeness, imputed values and training percentile excursions. An eight-minute simulated delay removed 43 scores and ten minutes removed all 3,383 under the eight-minute age limit.

### Catalog sensitivity

In Q2 2024 the editions agreed with 967 of 968 verified labels. The mismatch was the June 14 06:00 UTC issue. Across 2,136 comparable windows before XRS screening, 24 were positive only in SWPC. Overlapping windows amplify individual event differences.

For the 2025 audit, the prediction digest was fixed before acquiring the later composite and science XRS files. Raw catalog membership agreed across all 3,383 hours. Require a usable GOES-18 or GOES-19 measurement at every minute including both endpoints. Each positive peak requires M1.0+ flux within two minutes on the other instrument. Exclude negative windows with a strong flux excursion. This removed 46 hours for coverage, 92 for peak disagreement and 43 for a strong signal without a new onset. The resulting 3,202 hours include 1,358 positives and 147 distinct onsets. Brier was **0.18058** vs 0.21372 persistence and 0.25497 climatology. The screen conditions on future coverage. This is a verification sensitivity on the same forecasts, with maturity at receipt on December 11, 2026. [NOAA composite](https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes/multi/l2/data/xrsf-l2-flrpt_science/csv/) · [Verification lock](../configs/data/composite-check-v1.lock.json)

### Quiet to active

Require fully observed, below-M1 trailing XRS-B to enter the proxy cohort. Separately verify the first reported strong onset after complete catalog silence. Confirm warnings on the second consecutive qualifying hour, reset after gaps and match each episode to one onset. Probability scores retain the standard 24 h target.

At 72 h the audit had 404 eligible forecasts, 402 verified hours and four reachable first events out of 13. The selected model missed all four, raised two false episodes and had no measurable warning lead. Full logistic and CUSUM each detected one with 17.83 h lead and four and three false episodes respectively. Full vs core Brier difference was −0.00135 (weekly 95% interval −0.00517 to +0.00059).

Eight exploratory expanding folds from July 2023 through June 2025 used the previous quarter for thresholds. Of 38 first events, 13 were reachable under the 72 h rule. Core detected 3/13 with seven false episodes and 21.48 h median lead. Full detected 4/13 with six false episodes and 9.75 h median lead. EWMA and CUSUM each detected 3/13. Full minus core Brier was +0.00140 (−0.00317 to +0.00569). At 24/48 h, full detected 38/98 and 15/41, with 36 and 14 false episodes. These different cohorts provide insufficient evidence for a specialized warning policy.

## Reproduce and replay

From the repository root, use an activated CPython 3.12.5 environment. The optional [Q2 reconstruction](GOES_ARCHIVE_DEVELOPMENT.md#reproduce-and-inspect) enables the earlier catalog cross-check. The following commands restore exact source bytes or fail on digest mismatch.

```powershell
python -m pip install -c configs/science/phase3-constraints.txt -e ".[data,science,test]"
python -m helioguard.data.acquire archive --config configs/data/operational-editions-v1.json --root data/raw/phase3
python -m helioguard.data.acquire archive --config configs/data/operational-editions-v1.json --root data/raw/phase3 --bulletins
python -m helioguard.data.edition_study
python -m helioguard.evaluation.campaign
python -m helioguard.evaluation.sensitivity
python -m helioguard.data.acquire archive --config configs/data/composite-check-v1.json --root data/raw/composite-check-v1
python -m helioguard.evaluation.composite_check
python -m helioguard.service.research
python -m pytest -q
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
$env:HELIOGUARD_WEB_ROOT = "frontend/dist"
$env:HELIOGUARD_REPLAY_CONTEXT_HOURS = "168"
python -m uvicorn helioguard.api:app --host 127.0.0.1 --port 8000
```

Open [Verification](http://127.0.0.1:8000/verification?run=goes18-research-4e5f108087050724), choose **Explore the historical forecasts**, then request scored results. The week-long context accommodates multi-day edition delays. Edge via FastAPI and Vite saw 145 attempts and 48 mature outcomes at the August 7 cursor. Earlier views keep outcomes hidden.

Two builds matched on the grid, splits, decisions, predictions, results, sensitivities and verification. The two late checks also matched. See `experiments/outputs/phase3-v1/` and `artifacts/phase3/<run_id>/`. The issue SHA-256 starts `686fe586432fd32c`, model `931c640b55912d5e` and forecasts `2194d6a800f08a59`. The verification-only command enforces the full pinned prediction digest. A different numerical environment may require a separately frozen replication. The manifest includes the actual fit time. All 3,406 stored probabilities agreed with batch scoring within 2.3 × 10⁻¹⁶.

The full run passed 85 Python and 57 dashboard tests. Both the Python wheel and production frontend built. The browser check exercised both HTTP paths, restart persistence, a pending run, an unknown run and a live abstention. To repeat with live and Q2 data loaded, follow the [browser setup](../frontend/README.md) and set `HELIOGUARD_RESEARCH_RUN` to the published run ID. Vite warned about the large lazy Cesium chunk and ignored two Zod comment annotations.

**Next gates.** Collect timestamped live observations and first reports through corrections. Compare the live product against GOES-18 on common windows, including outages and satellite switches. Extend quiet-event support across solar regimes and define warning costs. Review promotion criteria and lock the final protocol before opening H1 2026.
