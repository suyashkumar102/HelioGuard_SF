# Experimental live forecasting

## Live transfer and verification

The original issuer accepted the SWPC feed but rejected the trained archive model because its source and scope identified it as a hindcast artifact. The live workflow pins the original bundle and a separate source comparison. The comparison aligns one-minute operational GOES-18 NetCDF and SWPC GOES-18 JSON through the same feature calculation and historical four-minute cutoff. The runtime uses actual local receipt times and rejects observations after the cutoff. It also retains the existing four-minute feature lag. GOES-18 and GOES-19 are not interchangeable here. [Operational archive](https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes/goes18/l2/data/xrsf-l2-avg1m/2026/12/) · [SWPC seven-day primary feed](https://services.swpc.noaa.gov/json/goes/primary/xrays-7-day.json).

The paired report used six released days and **72 comparable hourly issues across four UTC dates**, every one without an M-level excursion in the preceding 72 hours. The absolute calibrated probability difference was **0.474 percentage points at the 95th percentile and 0.602 points at maximum**. No selected-feature null masks or persistence bins disagreed. At minute level, 8,332 overlapping XRS-B slots were usable on both products. The archive alone had 301 additional usable slots and SWPC alone had two. All paired SWPC feature windows were degraded with missing secondary-channel signals. The model uses nine XRS-B features. The comparison measures agreement between assembled inputs, with overlapping windows. It does not measure prospective skill, arrival latency or solar-storm coverage.

The first saved experimental issue was **2026-12-11 17:24:30.709976 UTC**, ending at the same time December 12. The probability was **9.1967%**, compared with **33.5018%** for fitted XRS persistence. Its ID is `fcst_232e41fb664340f99828fc2caef533bc` and model ID is `goes18-research-4e5f108087050724-history_logit-swpc-7383b0cae4b5`. The usable XRS-B minute closed 4.51 minutes before issue. The preceding 15-minute window had 100% usable XRS-B and 0% usable XRS-A. No model inputs were imputed. Background and recent activity contributed −1.668 and −1.176 on the raw log-odds scale. Two peaks were outside the central 98% of their fitting ranges. The same issue was returned after a collector restart. The seven-day warm start records data when it arrives now and cannot generate past issues.

At the next scheduled hour, the collector created `fcst_8dd474ccefe64a1e86a70756b1255d30` at **2026-12-11 18:00:18.706409 UTC** with **8.9982%**, the same baseline, and fresh GOES-18 input. The API returned both saved issues in chronological order and zero mature outcomes.

Daily SWPC verification waits until midnight UTC four days after the horizon-end date. Both editions must have observed receipt times, adequate archived edition support and fully parsed X-ray event rows. A subsequent complete edition can revise the label at its new receipt clock. A format check used two real settled editions from December 6–7 and produced a negative research label at the actual second receipt, December 11 at 17:39:15.921540 UTC. This format check was independent of the live forecast. The first live outcome awaits settled editions. [SWPC daily editions](https://www.ngdc.noaa.gov/stp/space-weather/swpc-products/daily_reports/solar_event_reports/2026/12/).

## Run the online workflow

From the repository, build the frontend with `npm --prefix frontend run build` and use the same Python environment as the historical study. The licensed dependencies and checkpoint reproduction instructions remain in [Retrospective results](RETROSPECTIVE_RESULTS.md) and [third-party notices](../THIRD_PARTY_NOTICES.md). The example below uses the captured local evidence. Paths under `artifacts/`, `data/` and `experiments/outputs/` are runtime or research files outside tracked source.

```powershell
$parent = 'artifacts/phase3/goes18-research-4e5f108087050724/manifest.json'
$parentHash = 'b3e4bb5fb61ee574c6cb82d952b6990baf717f124e4621c7b7075e621bd53931'
$report = 'experiments/outputs/p45-live/compatibility-v2.json'
$reportHash = '7383b0cae4b51886129f16613cd8494337ff0f32616c22235bb478392ed272ff'
python -m helioguard.service.live --ledger data/processed/helioguard-p45-experimental.sqlite3 --captures data/raw/p45-live --bundle $parent --bundle-sha256 $parentHash --experimental-compatibility $report --compatibility-sha256 $reportHash --poll-seconds 60 --verify-experimental
```

```powershell
$env:HELIOGUARD_LEDGER_PATH = 'data/processed/helioguard-p45-experimental.sqlite3'
$env:HELIOGUARD_WEB_ROOT = 'frontend/dist'
$env:HELIOGUARD_REPLAY_CONTEXT_HOURS = '168'
$env:HELIOGUARD_WARNING_PREVIEW_PATH = 'experiments/outputs/p45-warning/v2/report.json'
$env:HELIOGUARD_WARNING_PREVIEW_SHA256 = 'ad8157cb89c64a53ed62435d07d5b6327c6758d50cb2698a980bc27d9304f32d'
python -m uvicorn helioguard.api:app --host 127.0.0.1 --port 8014
```

Open `http://127.0.0.1:8014/live`. The Live page polls every minute and the collector issues at most once per UTC hour. Keep both terminals running. Each forecast stores its actual issue time, visible input snapshot and separate validity horizon. The chart leaves gaps across abstained or missing hours. The archived case page is available from the same server, and the extracted judging ZIP runs independently with an empty live ledger.

To regenerate compatibility evidence from the pinned receipts, use `python -m helioguard.evaluation.live_compatibility data/raw/p45-parity-v1 --report experiments/outputs/p45-live/recheck.json`. The new assessment timestamp changes the report digest. Verify the new evidence and supply its digest explicitly before use. The qualification tolerances are 2 percentage points p95 and 5 points maximum, with no selected null-mask or persistence-bin disagreement. An invalid report, target mismatch, stale inputs, satellite change, missing required feature or recent M-class activity leads to abstention.

## Warning and quiet-period research

The independent simulator evaluated **264 settings** on the four pinned Phase 4 decision folds. Each warning starts at the actual confirmation hour. One-to-one matching credits confirmed 24-hour windows to verified onsets. Hours during missing data are not counted as visible warning hours. The fold event counts 242, 266, 204 and 103 are within-fold support. The periods can overlap across refits. At the illustrative 35% cut with two confirmations and no cooldown, fixed policy recalled **2.9–9.7%** of events and logged **1.9–8.4 warning hours/day** across folds. Renewal recalled **24.4–41.7%** while logging **20.4–22.9 hours/day**. It renewed at 23:00 UTC December 26 in the separate expiry regression, 158 minutes before the observed onset. Fixed expiry missed that event. The policy comparison did not use that case to select parameters. Without agreed burden limits, the app provides research previews and does not issue notices.

Regenerate the report with `python -m helioguard.evaluation.warning_preview r01 <forward-manifest-sha256> experiments/outputs/p45-warning/recheck`. The integrity pins are in [the evidence configuration](../configs/science/p4-evidence-v1.json). The report powers the two-policy comparison in Verification and can be included in the offline build with `scripts/build_demo.py --warning-preview <report.json> --warning-preview-sha256 <hash>`.

The 2022 GOES-18 archive warm-up before the first development issue is too short for a separately embargoed cohort. The paired source comparison contained no strong excursion. A separate post-holdout scan of **37 complete SWPC editions** from November 1 through December 7 found **14 M1.0+ onset timestamps**, four with at least 72 hours of complete preceding catalogue coverage and no earlier M1.0+ report. The scan pinned receipt digests in `experiments/outputs/p45-quiet/catalogue-readiness.json`. These four candidates still need matched XRS coverage, vetted event identity and independent group review. No model was selected or scored on them. [November NOAA editions](https://www.ngdc.noaa.gov/stp/space-weather/swpc-products/daily_reports/solar_event_reports/2026/11/) · [Existing quiet results](EXPERIMENT_LOG.md).

## Adaption evidence and authorization

The existing four-fold candidate inventory was audited and regenerated at SHA-256 `1f754a5ff417fed913a798111020e606570ce891bc0ad3184a6fc38324d9d384`. The audit checks the pinned model and forecast files, as-of clocks, the exact fitted sigmoid and the signed contributions. The local editorial queue contains **5,922 drafts**, **1,966 temporally reserved review drafts**, and **240 excluded near partition boundaries**. It omits outcomes and keeps all drafts ineligible for training or transfer. Chronological reservation alone does not verify independent storms, templates or rights. The grounding validator permits only server-available fact IDs and required caveats, renders numbers from evidence and uses local rules on invalid or absent plans. The browser’s briefing can also use the pinned replay facts when its briefing endpoint is unavailable.

Reproduce the editorial queue with `python -m helioguard.evaluation.briefing_review <candidates.jsonl> <candidate-sha256> <new-output-folder>`. The proposed trial is Qwen3.5-0.8B LoRA SFT against the same unadapted model and deterministic rules. The project requires at least 1,200 rights-cleared training rows and 20 blind independent groups per intent. Current eligible counts are zero. Use the existing storm-group comparison, identical prompts and controlled decoding, record raw grounding failures before fallback, and measure numerical fidelity, usefulness and latency. Seek one capped trial after the corpus and rubric qualify and a quote and balance are known. A proposed ceiling is the smaller of 1,000 credits and the confirmed balance less a 250-credit reserve. Current approved spend is zero. [Provider model limits](https://docs.adaptionlabs.ai/autoscientist/supported-models/) · [Training interface](https://docs.adaptionlabs.ai/autoscientist/running-autoscientist/).

## Release checks

- Python suite **128 passed**, frontend suite **59 passed**, production frontend built, and offline checkpoint integrity passed. The Python suite used a temp folder on the drive with free space after the default Windows temp drive filled.
- Edge exercised the live receipt, score, baseline, signed effects and pending outcome, the two-policy control and the briefing. The extracted Windows build passed two clean offline launches with both replay cases, server-side outcome gating, rewind, Cesium and the 2D fallback.
- The verified experimental-demo Windows ZIP SHA-256 is `c766a8209979863468f2b89c5bddf78fc099a8695d002ee3b30a7553542d4871`. The final-test interval remains sealed. The release is ready for an experimental demo and prospective data collection. Operational promotion, public alerts and a trained Adaption integration still require separate evidence and approvals.
