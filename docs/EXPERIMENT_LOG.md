# Forecast experiment results

The forward-fold, reliability and quiet-period experiments below use previously examined development data. The sealed final test was excluded.

### Phase 5 feature-block comparison

On 12 December 2026, the 18-feature core raw model scored 0.181544 Brier and 0.535067 log loss, against 0.181364 and 0.534073 for compact raw, on 7,680 matched development hours. The paired weekly Brier delta was +0.000180, with a 95% interval from −0.001426 to +0.001827. Core won three of four folds and missed the pooled follow-up gate. Retain the shipped compact sigmoid with its existing research and experimental scope. The warning preview reproduced exactly. Independent quiet-event support and briefing training eligibility remain pending. [Frozen design, results and scientific handoff](team/PHASE5_SCIENCE_HANDOFF.md)

### Model and reliability findings

Use expanding training from 15 September 2022 UTC, followed by 3 months of selection, 6 of calibration, 3 of decision and 3 of evaluation. The input grid stops before H1 2026. Each role requires the 24 h horizon plus 73 h to finish strictly before the boundary and the label to mature before it. Fit preprocessing on training rows, refit on train plus selection, learn maps on calibration alone and freeze choices on decision. The August–December 2025 audit is regression-only. Scores below evaluate refits of each recipe on the same 7,680 hours (4,632 positive, 650 distinct onsets), from 8,372 eligible attempts and 8,128 issued scores. No class balancing.

| Method | Brier | Log loss | AP | AUC |
| --- | ---: | ---: | ---: | ---: |
| Fit climatology | 0.26382 | 0.72089 | 0.55437 | 0.40427 |
| XRS persistence | 0.22735 | 0.64807 | 0.68192 | 0.62371 |
| Flux deciles | 0.21086 | 0.61238 | 0.77718 | 0.72893 |
| Compact sigmoid | 0.18803 | 0.54994 | 0.85074 | 0.77799 |
| Compact raw | 0.18136 | 0.53407 | 0.86181 | 0.79293 |
| Compact isotonic | 0.19939 | 0.83103 | 0.84803 | 0.78291 |
| Full logistic raw | 0.18073 | 0.53225 | 0.86448 | 0.79498 |
| LightGBM-7, decision mapping | 0.18769 | 0.55636 | 0.84175 | 0.77691 |
| XGBoost-3, decision mapping | 0.18754 | 0.55849 | 0.83919 | 0.77725 |
| Forward selection policy | 0.18215 | 0.53598 | 0.86159 | 0.79163 |

The reference climatology varies across folds. The compact sigmoid Brier skill against it was 0.28729. Released 7/27-day rate Briers were 0.27756/0.26965. Full raw beat compact sigmoid in three quarters. Its paired Brier difference was −0.00729, weekly 95% interval [−0.01682, +0.00127]. Only one of six calendar-block checks excluded zero (2,000 draws, 4/7/27 day widths, zero and half-block offsets). Full raw gained only 0.00063 over compact raw, inside the 0.002 simplicity tolerance. Both logistic models retained identity on all four decision blocks. Compare raw again on independent evidence. A change to the shipped calibrator is unjustified.

| Forward quarter | Matched / onsets | Compact sigmoid Brier | XRS persistence | Full raw |
| --- | ---: | ---: | ---: | ---: |
| 2024 Q3 | 1,854 / 266 | 0.13071 | 0.19749 | 0.12122 |
| 2024 Q4 | 1,864 / 204 | 0.17290 | 0.22354 | 0.17059 |
| 2025 Q1 | 1,978 / 103 | 0.23238 | 0.25652 | 0.21078 |
| 2025 Q2 | 1,984 / 77 | 0.21158 | 0.22975 | 0.21592 |

Above the refit median 72 h background, compact sigmoid Brier was 0.17930 across 5,888 hours vs 0.21669 across 1,792 lower hours. Both 2024 quarters had no low-background support. This mixes season and activity. In 2025 Q2 the high-background slice scored worse (0.2276 vs 0.2057). Degraded inputs scored 0.20196 vs 0.17850 normal. In the 50–60% bin 1,117 forecasts averaged 54.9% while 46.5% verified positive (38 weeks, interval 35.9–57.5%). These intervals describe historical rates.

### Warning burden and quiet failures

At 0.35 the original audit has 1,946 positive predictions in 3,383 hours. Of these 1,876 directly followed another positive hour. In the separate 7,482 decision hours, 0.35 flagged 7,276 (23.34 hours per covered day, 99.1% recall and 26.9% false alarm ratio). At 0.60 those values were 17.52 h/day, 81.3% and 20.1%. This is an illustrative scan on different regimes. Repeated positive hours are not independent notifications.

The 3, 19 and 22 August 2025 misses peaked at 34.22%, 17.73% and 22.88%. The 27 December event had all 22 eligible scores above the cut. Confirmation occurred 25 December 23:00 UTC. Its 24 h window expired **158 minutes** before the 27 December 01:38 onset. The uninterrupted run never confirmed again. Retain 0/4 under the original definition. Evaluate sustained risk expiry without retroactive credit.

For the new exploratory work, v1 used the later retrospective study cut as a reference. That cut postdates the early folds. Archive v1 as a descriptive check only. **Use v2**, which obtains the reference cut from decision-only TSS and caps decision false episodes at that reference for alternatives. Match one onset once, after the second consecutive qualifying hour. Reset on gaps. Keep unknown coverage censored. Compare compact plus CUSUM on the ordinary target. Compare pooled six-hour interval hazards against a direct logistic model on the conditional first-onset target. Stop exposure at the first event. Unverified partial horizons provide no training negatives.

| Quiet proxy | Supported quarters | Reachable / first events in supported horizons | Compact hits / false episodes | CUSUM hits / false | Hazard hits / false |
| --- | ---: | ---: | ---: | ---: | ---: |
| 72 h primary | 2 | 5 / 11 | 0 / 0 | 0 / 1 | 0 / 1 |
| 48 h sensitivity | 4 | 15 / 34 | 0 / 2 | 2 / 4 | 5 / 3 |
| 24 h sensitivity | 4 | 50 / 77 | 6 / 3 | 9 / 0 | 6 / 3 |

At 72 h, 273 of 274 quiet issues were verified. One decision quarter lacked a cohort and another lacked a reachable event. No weekly event interval was estimable. Persistence also detected zero with one false episode. Conditional hazard Brier was 0.07809 and 0.19972 against direct logistic 0.07761 and 0.20155. The shorter windows have different targets, support and realized burden. The 48 h hazard result is a lead for independent study only. See `study.json` for unresolved alerts, hits at minimum 1/3/6 h lead and exclusions for ongoing events. These periods overlap previous explorations.

### Reproduction

Run from the repository root with the [pinned environment](../configs/science/phase3-constraints.txt) and the exact local retrospective study outputs. Manifest bytes include original fit metadata. A different rebuild requires a newly reviewed input lock. Use fresh run names. The final two commands take the SHA-256 of the newly produced forward manifest.

```powershell
python -m helioguard.evaluation.development
python -m helioguard.evaluation.forward repro01
$sha = (Get-FileHash experiments/outputs/p4-forward-v1/repro01/manifest.json).Hash.ToLowerInvariant()
python -m helioguard.evaluation.transitions repro01 $sha repro01
python -m helioguard.evaluation.briefing repro01 $sha repro01
python -m pytest -q tests/science
python -m pytest -q tests
```

Local results live under `experiments/outputs/`. The [hash index](../configs/science/p4-evidence-v1.json) identifies transferable evidence and identifies the corresponding local experiment outputs.
