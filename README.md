<img width="1876" height="907" alt="Screenshot 2026-12-13 101540" src="https://github.com/user-attachments/assets/fae24717-3f50-4f76-a153-2fe98dd3033a" />
# HelioGuard

HelioGuard is a research application for estimating the probability that at least one new M-class or stronger solar flare will begin in the 24 hours after forecast issuance. It uses NOAA GOES-18 X-ray observations and presents the estimate alongside data-quality checks, model explanations, and historical verification. The live forecasting workflow is experimental and public warning delivery is disabled.

[Reading a forecast](#reading-a-forecast) · [Model training](#model-training) · [Scientific evidence](#scientific-evidence) · [Local development](#local-development) · [System architecture](#system-architecture)

## Reading a forecast

A solar flare is a sudden release of radiation from the Sun. NOAA classifies flares from A through X using the peak X-ray flux. Each successive class starts at ten times the flux of the previous class. This project forecasts **M1.0 or stronger**, which begins at 10⁻⁵ W/m² in the GOES 1–8 Å band. The event being predicted is a **new onset** anywhere on the visible solar disk, after the issue time and within the following 24 hours. An event that was already underway belongs to an earlier forecast window. [NOAA flare classification](https://www.spaceweather.gov/phenomena/solar-flares-radio-blackouts) · [Forecast target definition](docs/decisions/0001-forecast-target-and-temporal-validation.md)

Suppose the app shows **30%** at **03:00 UTC**. The model is estimating the chance of at least one qualifying flare beginning between that issue and **03:00 UTC the following day**. If probabilities are well calibrated, about 30 out of 100 comparable forecast windows assigned 30% would contain a qualifying onset. Whether the current live forecasts meet that standard remains under evaluation.

| Field | How to interpret it |
| --- | --- |
| **Forecast probability** | The model’s numerical estimate for the 24-hour window. |
| **Reference forecast** | A simpler estimate derived from whether the previous 24 hours reached M-level X-ray intensity. The comparison provides a check against relying on recent activity alone. |
| **Data quality** | Whether the source, freshness, and coverage of the inputs met the checks at forecast issuance. The recorded reason explains cases with gaps or unavailable probabilities. |
| **Historical reliability** | How often an event followed predictions of a similar size in the historical audit. A reliability interval describes uncertainty in that historical rate. |
| **Research risk band** | A label assigned from the probability using configurable cutoffs. It is separate from the data-quality and reliability assessments. |

## Application interfaces

| Page | Function |
| --- | --- |
| **Home** | An interactive solar-system illustration with a separate clock. Pause, 1x, 10x, and 100x change the scene’s playback speed. |
| **Live** | GOES-18 X-ray readings in two bands, an interactive chart, the latest saved forecast, its reference estimate, hourly history, research advisories, and data provenance. The chart can display 15 minutes through 72 hours of observations. Each issued forecast covers the following 24 hours. |
| **Explainability** | The strongest readings behind a saved forecast, whether the estimate changed since a comparable issue, and where current values sit within the model’s historical ranges. **Forecast DNA** uses complete sets of real readings reconstructed from the bundled archive to calculate example probabilities. **Technical details** shows the nine individual model contributions and the calibration calculation. |
| **Replay** | Two guided NOAA cases with a clock that controls what evidence is available. A daylight globe follows the replay time. Policy simulations compare fixed and renewable advisory windows against observed onsets. The full timeline supports inspection of available runs at selected times. |
| **Verification** | Historical probability error, comparison with simpler methods, reliability by probability range, and quiet-to-active results. The detailed view includes event support and uncertainty. |
| **Support** | The flare definition, data sources, timing assumptions, and what the model can establish from the evidence. |

### Data provenance

- **Live readings** come from NOAA. Published probabilities are read from stored hourly forecast records and retain their original issue times. The collector can receive new readings between forecasts.
- **Replay and Verification** read a checksum-verified historical checkpoint. The two guided dates are selected examples. Their readings, predictions, and outcomes come from that checkpoint.
- **Forecast DNA** recomputes the probability using observations available at each selected historical cutoff. It uses whole observation windows, checks that the inputs fit the model’s supported ranges, and stores no new forecast in the live ledger.
- **Upload NOAA files** runs a separate historical calculation on user-supplied operational X-ray files. The Home scene uses a simulation clock and procedurally generated eruptions.

## Observations, inputs, and outcomes

### What the satellite measures

The X-Ray Sensor on GOES records one-minute averages in two wavelength bands. The chart displays **XRS-A (0.5–4 Å)** and **XRS-B (1–8 Å)**. The selected model uses XRS-B for all nine inputs. On the chart’s logarithmic scale, each standard tick represents a tenfold change in flux. Gaps indicate missing or unusable samples. [NOAA GOES X-ray observations](https://www.spaceweather.gov/products/goes-x-ray-flux)

| Input group | Measurements | Purpose |
| --- | --- | --- |
| **Background (3)** | Six-hour median, 24-hour floor, and 72-hour floor | Describe typical and lower X-ray levels. The floor is the 10th percentile over the specified window. |
| **Recent peaks (4)** | Highest usable reading over 1, 6, 24, and 72 hours | Capture how intense recent activity has been at different timescales. |
| **Strong excursions (2)** | Counts of grouped M-level X-ray excursions over 24 and 72 hours | Summarize how often the recent signal crossed the M-level flux threshold. The counts come from the X-ray series. Verified flare outcomes come from NOAA event reports. |

### Keeping future information out of the inputs

The system records when a reading was taken and when it was available. In live mode, availability uses actual receipt timestamps. For the historical archive, the study assumes a four-minute delay after each one-minute sample closes. In the 7 August case, for example, the **02:55 UTC** sample closes at **02:56 UTC** and becomes eligible at **03:00 UTC**, the time of issue.

The outcome is determined later from settled NOAA event reports. A verified positive means a qualifying onset began within the forecast window. A verified negative requires enough report coverage to establish that none began. A result can remain pending while reports mature, or be marked unverifiable if the evidence cannot establish an outcome. [Feature definitions and data handling](docs/DATA_AND_FEATURES.md) · [Outcome construction](src/helioguard/data/labels.py) · [NOAA event reports](https://www.spaceweather.gov/products/solar-and-geophysical-event-reports)

## Model training

### What the training file does

[The training entry point](src/helioguard/evaluation/campaign.py) coordinates dataset checks, model selection, fitting, calibration, and evaluation. It reads prepared historical forecast examples rather than collecting satellite data during training. The [data preparation module](src/helioguard/data/edition_study.py) builds the inputs and outcome records from archived GOES observations and SWPC event reports. [The model fitting code](src/helioguard/models/experiment.py) learns the model parameters when called by the training entry point.

1. **Load and verify the examples.** Each record contains an issue time, inputs computed from readings available at that time, and a historical outcome. The study loader checks the input files and the assignment of dates to evaluation periods before fitting.
2. **Compare candidate models.** The campaign fits candidate logistic and boosted-tree models on the training period and compares them on the later selection period. The selected **history logistic regression** model uses the nine inputs listed above.
3. **Refit the selected model.** The final fit uses the training and selection periods together. Preprocessing learns how to center and scale each input on the fitting data. The logistic model learns a weight for each input and combines those weighted values into a score.
4. **Calibrate and choose the operating point.** A separate historical period is used to fit probability mappings. The decision period is used to choose the mapping and the study threshold. The exported model uses a sigmoid mapping, a smooth curve that converts the score into a probability.
5. **Evaluate and export.** The campaign measures performance on the later development audit and exports the fitted model, forecast evidence, and comparison results. An export check verifies that the saved model reproduces the evaluated probabilities.

### Chronological evaluation protocol

| Period, UTC | Purpose |
| --- | --- |
| 15 Sep 2022–Dec 2023 | Fit candidate models and their preprocessing. |
| Jan–Aug 2024 | Compare candidates. Include eligible rows in the final refit after model selection. |
| Sep 2024–Feb 2025 | Fit probability mappings using the refitted model. |
| Mar–Jul 2025 | Choose the probability mapping and study threshold. |
| Aug–Dec 2025 | Evaluate the frozen choices on development data. |
| Jan–Jun 2026 | Sealed final-test interval reserved for independent evaluation. |

These are calendar periods. The protocol also checks that each eligible example’s outcome was available for its assigned role and applies a time buffer to limit overlap across boundaries. [Versioned study protocol](configs/science/phase3-v1.json) · [Study dataset checks](src/helioguard/evaluation/study.py)

### What the explanation can show

For this model, each signed contribution is the learned weight times the corresponding standardized input. The contributions add to the starting score, and calibration converts the resulting total into the displayed probability. A positive contribution raises that score and a negative contribution lowers it. The magnitude is measured in score units. This explains the model’s calculation, while a physical explanation of why a flare occurred requires other evidence.

**Forecast DNA** uses the same calculation with complete input sets reconstructed from real past readings. Keeping each observation window together preserves relationships among the nine inputs. The lab filters scenarios by required coverage, historical fitting ranges, and the supported quiet-window conditions. **Did the forecast change?** uses consecutive saved issues from a compatible model so the comparison refers to the same calculation. [Explanation and sensitivity analysis](src/helioguard/service/forecast_lab.py)

## Scientific evidence

### Results from the historical development audit

| Measure | Result |
| --- | --- |
| Evaluation period | August through December 2025 UTC |
| Matched forecast hours | **3,383**, including 1,467 positive windows from 151 distinct qualifying onsets |
| Brier score | **0.18098** for HelioGuard · **0.21115** for XRS persistence · **0.25444** for the training-period average |
| Improvement against XRS persistence | **14.3% lower Brier score** on the same forecast hours |
| ROC AUC / average precision | **0.7983 / 0.7146** |
| At the 35% study cutoff | **85.0% recall**, **64.1% precision**, **35.9% false-alarm ratio** across the matched hours |
| First strong flares after 72 quiet hours | **0 of 4 eligible onsets detected**, with **two false advisory episodes** under the quiet-event policy |

**Brier score** measures how far the probabilities were from the eventual yes-or-no results. Lower is better. The **reliability chart** groups predictions by chance and compares those chances with how often a flare followed. The hourly forecast windows overlap, so several windows can refer to the same flare. Historical uncertainty on the chart is estimated by resampling whole UTC weeks.

**Precision** is the share of flagged forecast windows that contained a flare. **Recall** is the share of flare-containing windows that were flagged. The **false-alarm ratio** is the share of flags for which no flare followed. These three values depend on the chosen cutoff. Measures such as ROC AUC and average precision describe how well the model ranks windows across different cutoffs.

The two reference probabilities come from historical event rates for windows with and without an M-level X-ray reading in the preceding day. That explains why the reference can stay constant over successive hours even when HelioGuard’s estimate moves.

The results above measure **historical development performance**. The first-onset result shows where improvement is needed, and accuracy on new live events remains under evaluation. The January–June 2026 final-test interval remains sealed. [Forecast methods](docs/FORECAST_METHODS.md)

### Archive-to-live compatibility

The pinned model was checked against **51 paired GOES-18 forecast inputs over four UTC days**, comparing archived measurements with the SWPC feed used by the collector. The largest probability difference was **0.60 percentage points**. All matched windows were quiet by the study’s M-level X-ray criterion. This check measures agreement between the two data sources. Forecast accuracy on new live events requires outcomes collected after issue. [Source-compatibility report](configs/demo-model/live-compatibility.json)

### Historical case studies

| Forecast issue, UTC | HelioGuard | Reference | Verified outcome |
| --- | ---: | ---: | --- |
| 7 Aug 2025, 03:00 | **79.2%** | 69.8% | An **M3.9** flare began at **10:40 UTC** that day. The forecast exceeded the 35% study threshold. |
| 2 Aug 2025, 20:00 | **29.0%** | 33.5% | An **M2.9** flare began at **13:50 UTC** on 3 August. The estimate fell below the threshold, so the study counted it as a miss. |

Both cases were selected after outcome verification to illustrate forecast interpretation. The matched historical audit provides the basis for assessing aggregate performance. In the second case, a 29.0% probability still allowed for a flare. The **miss** refers to the decision rule because 29.0% was below the chosen 35% cutoff.

Replay also separates a probability estimate from an advisory policy. The first answers how likely an event is. The second decides when to open an advisory window, how many consecutive qualifying forecasts are needed, and whether the window can renew after expiry. Different policies can use the same forecasts and yield different amounts of time under advisory.

## System architecture

```mermaid
flowchart LR
    A["NOAA GOES X-ray readings"] --> B["Receipt times and input quality checks"]
    B --> C["Features from readings available at issue"]
    C --> D["Pinned model and calibration"]
    D --> E["SQLite forecast ledger"]
    F["Settled NOAA event reports"] --> G["Outcome verification"]
    G --> E
    E --> H["FastAPI"]
    H --> I["React dashboard"]
    J["Checked historical archive"] --> H
```

1. **Collect and timestamp.** The live collector stores readings with their observed receipt times. The historical study reconstructs availability four minutes after each one-minute sample closes because original receipt times are unknown.
2. **Check the inputs.** Each live attempt preserves a snapshot of what was available at issue time. Source, freshness, coverage, and required features determine whether the model can score it. The experimental live model is limited to windows without an M-level X-ray excursion during the previous 72 hours.
3. **Score and explain.** A checked model produces an estimate or records why it was withheld. The explanation recomputes the forecast from the saved inputs, verifies the result, and shows how each reading moved the score.
4. **Save and verify.** The ledger keeps one attempt per run and hourly slot. Outcomes use settled NOAA reports once the forecast window is over and the evidence is ready. The offline package keeps replay evidence available through a read-only database. [System architecture](docs/ARCHITECTURE.md) · [NOAA X-ray observations](https://www.spaceweather.gov/products/goes-x-ray-flux) · [NOAA event reports](https://www.spaceweather.gov/products/solar-and-geophysical-event-reports)

### When a forecast is withheld

The live estimator requires an approved data source, sufficiently recent readings, adequate coverage, the features the model needs, and a compatible model version. It is limited to the tested quiet-window conditions. If any required check fails, the ledger saves the reason and returns an unavailable probability. A numerical value of zero would mean a different thing, namely a model estimate of zero probability.

### Main implementation files

| File | Responsibility |
| --- | --- |
| [Live collector](src/helioguard/service/live.py) | Receives NOAA observations, saves available input snapshots, and schedules hourly attempts. |
| [Temporal features](src/helioguard/features/temporal.py) | Calculates historical inputs and checks source, freshness, and coverage. |
| [Training campaign](src/helioguard/evaluation/campaign.py) | Fits, selects, calibrates, evaluates, and exports candidate models. |
| [Forecast issuance](src/helioguard/service/issuance.py) | Checks whether a forecast can be produced and saves the resulting attempt. |
| [API](src/helioguard/api.py) | Serves readings, saved forecasts, explanations, replay, and verification evidence. |
| [Frontend](frontend/README.md) | Documents the dashboard, its data connection, and browser tests. |

## Local development

Use **Python 3.11+** and **Node.js 20.19+ on the 20.x line or 22.12+**. Run the commands from the repository root.

### Offline replay

For the packaged Windows release, launch **HelioGuard.exe** from the extracted ZIP. Extract the entire ZIP and keep the `_internal` directory beside the executable. Keep at least 500 MB of free temporary space.

The following PowerShell commands build and start offline replay from source.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
npm --prefix frontend ci
npm --prefix frontend run build
.\.venv\Scripts\python.exe scripts/demo.py --port 8010
```

On macOS or Linux, use `python3 -m venv .venv` and replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`. Open the address printed in the terminal, normally [http://127.0.0.1:8010](http://127.0.0.1:8010) for the command above. The offline launcher starts with an empty live ledger. After installation, Replay and Verification use the bundled checkpoint without internet.

### Run experimental GOES-18 forecasts

After building the frontend, install the upload dependencies and start the live application.

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[upload]"
.\.venv\Scripts\python.exe scripts/run_judges.py --open
```

This starts the collector and dashboard together and checks the pinned model before launch. The default address is [http://127.0.0.1:7188/live](http://127.0.0.1:7188/live). Use the printed URL if the port is already occupied. Keep the terminal open. The collector needs internet, an eligible GOES-18 source and sufficient usable history before the first probability. Automated outcome checks are a separate collector option.

For historical upload scoring, choose **Live → Upload NOAA files**, add three consecutive daily operational GOES-18 XRS NetCDF files, and click **Run historical forecast**. The form accepts up to eight files totaling 48 MiB. A valid estimate includes the reconstructed issue time, data coverage, model identity, and file checksums. [NOAA operational GOES-18 NetCDF files](https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes/goes18/l2/data/xrsf-l2-avg1m/)

### Reproduce the training workflow

Training is a separate research workflow. Offline replay and live inference load existing artifacts. To reproduce a fit, use a clean checkout with the [pinned research dependencies](configs/science/phase3-constraints.txt) and the archived NOAA source files required by the data preparation module. The archive bundled for replay supports inspection of the historical results. Full training requires the study export.

Once the source files are available, run the preparation and training modules in order. The example writes study results to a fresh directory.

```powershell
python -m helioguard.data.edition_study --output ./reproduction/study
python -m helioguard.evaluation.campaign --output ./reproduction/study
```

The first command produces the issue records, event editions, dataset metadata, and chronological split. The second reads those files, then writes the historical predictions, metrics, verification summary, and a record of the exported model. The [model manifest](configs/demo-model/manifest.json) identifies the version supplied with the application. [Forecast methods](docs/FORECAST_METHODS.md)

### Tests and reproducibility

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[data,science,test,upload]"
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
```

For the browser smoke test, start the offline replay server on port 8010. In a second PowerShell window, set `$env:HELIOGUARD_SMOKE_URL = "http://127.0.0.1:8010"` and run `npm --prefix frontend run test:demo`. It uses installed Microsoft Edge by default. [Browser test configuration](frontend/README.md#tests)

For a closer technical review, the [replay checkpoint manifest](src/helioguard/demo/manifest.json) describes the checked archive, the [model manifest](configs/demo-model/manifest.json) identifies the pinned deployment model, and the [Forecast DNA regression test](tests/science/test_lab_archive.py) checks that the default scenarios can be rebuilt from the archived observations.

## Data sources and licenses

HelioGuard uses NOAA GOES and SWPC data, NASA Blue Marble imagery, and credited Solar System Scope textures. The third-party notices cover data sources, imagery, and dependencies. [Third-party notices](THIRD_PARTY_NOTICES.md)
