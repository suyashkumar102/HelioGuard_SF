# Phase 5 science handoff

12 December 2026 · Suyash workstream · Base `5d06615f51520eed2ab081990191e0afbceecdbb`

**Release decision.** Retain the pinned compact sigmoid for hindcast and the separately qualified GOES-18 quiet-window experimental workflow. Use the research warning preview and local briefing. The new 18-feature experiment does not meet the research follow-up threshold. [Task board](TASK_BOARD.md#suyash-science-status) · [Serving contracts](CONTRACTS.md)

## M1 · Frozen protocol and inputs

The [Phase 5 lock](../../configs/science/phase5-causal-block-v1.json) was written before fitting. Its SHA-256 is `fd05ae8eb2641ac1b00a6ff7725385966b582de9a7de352bb9ae009f00e6c603`. It inherits the [pinned forward protocol](../../configs/science/p4-forward-v1.json) and its file-level SHA-256 allowlist. The loader verified all eleven Phase 3 input pins, row clock and lineage checks, and bundle parity on 3,406 archived scores (maximum error 2.23 × 10⁻¹⁶). The approved development snapshot has 28,896 issue hours, 27,816 verified labels and 1,678 distinct onsets.

- Target is a new M1.0+ XRA onset in `(issue, issue + 24 h]`. Use GOES-18 observations visible at the issue cutoff under the four-minute reconstructed lag and up to 72 hours of past-only history. Support requires a normal or degraded feature row. Verified labels must mature strictly before their role ends, with the horizon plus a further 73 hours purged at the boundary.
- The four expanding folds assess 2024 Q3, 2024 Q4, 2025 Q1 and 2025 Q2. Train and select on earlier blocks, refit the declared recipes with train plus selection, and fit mappings on the dedicated calibration block. Decision stays earlier than assessment. Keep natural prevalence and compare probabilities on the intersection of issued scores and verified labels. August–December 2025 evidence serves only incumbent regression and the frozen warning diagnostic. H1 2026 remains sealed.
- The primary experiment compares the raw 18-feature core against the raw nine-feature compact model to isolate the added feature block from calibration. The core adds existing causal level, growth, variability and channel-ratio features and excludes the transition group. The full 23-feature model adds that group. Earlier-phase trees and isotonic results are recorded separately. The 0.35 cut here is a descriptive comparison, with deployment policy subject to separate decision evidence and approval.
- Report within-fold and pooled background and quality slices. Each fold’s background split uses its refit median of `floor_72h`. The excursion split uses `m_episodes_72h` at the issue, with zero, positive and unknown as distinct groups. The assessment periods have previously been examined and contain overlapping 24-hour targets. Reserve a new chronologically separated, storm-grouped cohort with as-of coverage before any confirmation.

## M2 · Matched development result

All recipes used **7,680 matched issue hours**, including **4,632 positives** and **650 distinct onsets**, from 8,372 eligible attempts and 8,128 issued scores. Lower Brier and log loss are better. TSS is hourly at the predeclared descriptive cut and does not measure episodes.

| Method | Brier | Log loss | Average precision | ROC AUC | TSS at 0.35 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fit climatology | 0.263819 | 0.720887 | 0.554370 | 0.404267 | 0.000 |
| XRS persistence | 0.227352 | 0.648068 | 0.681916 | 0.623708 | 0.311 |
| Compact sigmoid recipe | 0.188027 | 0.549939 | 0.850735 | 0.777991 | 0.195 |
| Compact raw | 0.181364 | 0.534073 | 0.861815 | 0.792932 | 0.286 |
| Core raw | 0.181544 | 0.535067 | 0.861671 | 0.792520 | 0.285 |
| Core sigmoid | 0.187911 | 0.549859 | 0.850897 | 0.778206 | 0.179 |
| Full raw | 0.180733 | 0.532248 | 0.864483 | 0.794978 | 0.285 |

The core raw model’s Brier delta against compact raw was **+0.000180**, with a paired weekly 95% interval of **−0.001426 to +0.001827** over 52 UTC blocks. All six preregistered 4-, 7- and 27-day block intervals crossed zero. Core won three quarters but its loss rose in 2025 Q2, from 0.212879 to 0.216856, and pooled log loss rose. The low-background slice (1,792 hours) and no-excursion slice (1,161 hours) also had higher Brier scores under core. Core’s Brier skill vs fold-fit climatology was 0.311861. The new recipe fails the 0.002 improvement gate and provides no basis for changing the incumbent. Per-fold artifacts include native model parameters, earlier decision scores, matched probabilities, reliability bins with support, regime metrics and paired intervals.

The archived August–December evaluation of the deployed hindcast artifact is a separate result. Its Brier score was 0.18098 against 0.21115 on 3,383 matched issues. Use that exact vintage when discussing the portable study. [Retrospective results](../RETROSPECTIVE_RESULTS.md)

## M3 · Quiet-event and warning decision

| Evidence set | Support | Result |
| --- | --- | --- |
| Archived 72 h study audit | 404 eligible forecast hours, 402 verified, 4 reachable first onsets out of 13 | Compact model detected 0 reachable onsets and produced 2 false episodes. |
| Examined 72 h forward folds | 2 supported folds, 274 issued, 273 verified, 1 censored hour. 5 reachable and 6 unreachable first onsets | Compact model detected 0 of 5 and produced 0 false episodes. Neither change features nor the conditional hazard detected a reachable event. |
| Post-holdout catalogue feasibility | 37 usable daily editions from 1 November through 7 December 2026 UTC, 14 M1.0+ onsets, 4 candidates with catalogue quiet | The paired XRS transfer begins on 8 December, after all four candidates. The evidence packet has 0 independently eligible and grouped storms. No transition scores or new threshold selections were made using these candidates. |
| Research warning preview | 264 variants reproduced byte for byte across four decision folds | Hold execution pending a burden budget and independent evidence. At 0.35 and two confirmations, fixed expiry hit 7/242, 21/266, 17/204 and 10/103 events with 0–24 false episodes. Renewal hit 65/242, 65/266, 62/204 and 43/103 with 9–41 false episodes and roughly 20.4–22.9 warning hours per day. |

The 27 December 2025 expiry regression reproduced a 158-minute gap between expiry and onset. Renewal covered that archived onset. The example is a regression check, and decisions use earlier folds. The 24/48-hour results remain labeled sensitivities. The 72-hour gate uses the prior target of 97 independent storms and an agreed warning burden. [Quiet and warning methods](../EXPERIMENTAL_LIVE.md#warning-and-quiet-period-research)

## M4 · Artifact and interface handoff

| Input | SHA-256 |
| --- | --- |
| `artifacts/phase3/goes18-research-4e5f108087050724/manifest.json` | `b3e4bb5fb61ee574c6cb82d952b6990baf717f124e4621c7b7075e621bd53931` |
| `artifacts/phase3/goes18-research-4e5f108087050724/model.json` | `931c640b55912d5eceb54e3e6de85ecd085957044c0baf06189e4882703767f1` |
| `experiments/outputs/p45-live/compatibility-v2.json` | `7383b0cae4b51886129f16613cd8494337ff0f32616c22235bb478392ed272ff` |
| `experiments/outputs/p45-warning/v2/report.json` | `ad8157cb89c64a53ed62435d07d5b6327c6758d50cb2698a980bc27d9304f32d` |
| Archived NOAA snapshot for the serving check | `4fe8e17b97c45289763e15f8ad9b2e7b66c59f1dece5c5a16aa2f780a383aa94` |

- **Venkatesh B2/B3.** Load the parent as `hindcast_only` and authenticate its separate transfer report to construct bundle `goes18-research-4e5f108087050724-history_logit-swpc-7383b0cae4b5`. Transfer covers 72 quiet GOES-18 pairs across four UTC days. Maximum probability difference is 0.602 percentage points. The original snapshot replay at 17:24:30.709976 UTC on 11 December 2026 reproduces probability **0.09196678493394202**, XRS persistence **0.3350182299605934**, and raw log odds **−2.6026360283990275**, all within 10⁻⁹. The sample is degraded because XRS-A coverage is missing. The controlled missing-feature specimen abstains with `missing_model_inputs` and a null score. Keep the preview scope and no active alert policy. [Existing live workflow](../EXPERIMENTAL_LIVE.md#run-the-online-workflow)
- **Simra U2–U4.** Both [response specimens](fixtures/science_phase5_v1.json) validate against the current v0 `latestForecastSchema`. Use the fixture wrapper for testing. The recorded issue time, availability and calibration label belong to the archived issue. The signed effects are additive on the raw log-odds scale. Keep study reliability intervals and warning scope adjacent to their cohort or policy label. [Contract C2](CONTRACTS.md)

## M5 · Adaption readiness and local baseline

The editorial queue reproduced **8,128 inspected candidates**, **5,922 editorial drafts**, **1,966 temporally reserved drafts** and **240 exclusions**. Eligible rights-cleared training rows and confirmed independent blind groups are both **0**. The local rule renderer passed 256 calls across the two genuine cases and four supported intents. Numbers matched the case, both outcomes were withheld before review, and unsupported fact IDs and omitted caveats reverted to the local answer. Local renderer p50/p95 was approximately 0.002/0.006 ms on the test machine. This timing excludes request and case-loading time. Usefulness and model comparisons need a blind review.

The Adaption training skill requires a ready dataset before the paid run. The team’s gate is 1,200 rights-cleared rows and 20 independent blind groups per intent. Public provider documentation lists `Qwen/Qwen3.5-0.8B` for LoRA SFT. Account quote, data transfer authorization and approved spend are pending. **Run status is blocked and approved spend is 0.** B4/U5 can use the validated local path with the existing source label. [Supported models](https://docs.adaptionlabs.ai/autoscientist/supported-models/) · [Launch and cost review](https://docs.adaptionlabs.ai/runbooks/autoscientist-app-walkthrough/) · [Provider terms and privacy links](https://docs.adaptionlabs.ai/resources/faq/#where-are-terms-and-privacy)

## Reproduce and verify

The local evidence lives under `experiments/outputs/phase5/`. The isolated `approved-inputs/` directory contains the exact Phase 3 artifacts named by the forward protocol, its two configs, and the read-only warning and briefing inputs from [the evidence register](../../configs/science/p4-evidence-v1.json). The archived receipt snapshot is stored there under `archived-noaa-snapshot.json`. On another checkout restore the same hashes before running the commands, using a fresh output name.

```powershell
python -m helioguard.evaluation.phase5 --input-root experiments/outputs/phase5/approved-inputs --output experiments/outputs/phase5/causal-block-reproduce
python scripts/verify_phase5_science.py --input-root experiments/outputs/phase5/approved-inputs --live-snapshot experiments/outputs/phase5/approved-inputs/archived-noaa-snapshot.json --output experiments/outputs/phase5/serving-check-reproduce.json
python -m pytest -q
```

Two CPython 3.12.5 runs matched all **31 non-timing artifacts** byte for byte.

| Evidence | SHA-256 |
| --- | --- |
| `causal-block-r01/manifest.json` | `535d2cd72b0f4f8f0e004e45d3aff4546c89837d96592c390fc8f4babebd6dbd` |
| `causal-block-r01/pooled.json` | `4b08c8215ae4b4ad2a698c2ed3a79538392bc14605c39a761e4fc836117976fb` |
| `warning-r01/report.json` | `ad8157cb89c64a53ed62435d07d5b6327c6758d50cb2698a980bc27d9304f32d` |
| `briefing-r01/report.json` | `5873ae860d005fac0a87562c419361e75de732586ee9de19fe29a039573e67e5` |
| `serving-check-r01.json` (includes measured timing) | `35324f61b066fa27ee1c776e28e2f4b78978b9a75c2e8b982dc85a4bb31a4c1e` |

Warning and briefing reproduction reuse the existing [warning](../EXPERIMENTAL_LIVE.md#warning-and-quiet-period-research) and [editorial queue](../EXPERIMENTAL_LIVE.md#adaption-evidence-and-authorization) commands inside the isolated input root, with the parent manifest and candidate inventory hashes recorded in the evidence register. The full Python suite passed **130 tests**, and both forecast specimens passed the frontend v0 Zod schema. Consumer review remains with B2 and U3.
