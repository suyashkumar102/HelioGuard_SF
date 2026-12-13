# HelioGuard

**How likely is a new M-class or stronger solar flare in the next 24 hours, and how much trust should we place in that probability?**

HelioGuard is a research prototype for forecasting at least one **new full-disk GOES M1.0+ onset** after issuance and up to and including 24 hours later. It studies activity across multiple timescales, checks whether probabilities match observed frequencies and investigates the first strong flare after quiet conditions. [Scope](docs/PROJECT_SCOPE.md) · [Target definition](docs/decisions/0001-forecast-target-and-temporal-validation.md)

**Available today.** The offline kit runs two historical forecasts with delayed outcome reveal. The online collector can issue experimental probabilities from the NOAA GOES-18 SWPC feed when the input checks pass. The separate experimental model identity is limited to windows without an M-level XRS excursion in the previous 72 hours. Prospective skill is unvalidated and public warnings remain off.

[Try the replay](#try-a-real-forecast) · [Scientific evidence](#scientific-evidence) · [Setup and tests](#local-development) · [Documentation](#project-documents)

## Phase 5 · QuartetOps

Phase 5 starts from the recovered source at `1952adb917462fea749bd04c2aa1ed084b2b2175`. Suyash owns forecasting science and model evidence, Venkatesh owns NOAA acquisition and serving, Sidhesh owns the illustrative Home solar system, and Simra owns the remaining product experience and judging flow. All four workstreams have tasks that can start with the preserved evidence and scoped fixtures.

The judging path uses two genuine offline forecasts and a separate live feed view. Phase 5 prioritizes measured forecast quality and warning burden, reliability of the live path, a single clearly labeled simulation clock, and fast access to scientific evidence. Feature promotion follows the integration checkpoints. [Phase 5 board](docs/team/TASK_BOARD.md) · [Ownership](docs/team/OWNERSHIP.md) · [Integration and judges’ walkthrough](docs/team/INTEGRATION_PLAN.md)

## Try a real forecast

**Windows kit.** Extract the entire supplied ZIP, keep `_internal` beside `HelioGuard.exe` and launch the executable. Keep the console open. Allow at least 500 MB of free temporary space. The [offline guide](docs/DEMO.md) covers rehearsal, packaging and recovery.

**From source.** Start from the repository root with `scripts/demo.py` and `src/helioguard/demo/research.xz` available. Use Python 3.11+ and Node.js 20.19+ on the 20.x line or 22.12+.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
npm --prefix frontend ci
npm --prefix frontend run build
.\.venv\Scripts\python.exe scripts/demo.py
```

On macOS or Linux use `python3` and `.venv/bin/python`. After installation, the local demo needs no network, credentials or retraining. It verifies the [compressed checkpoint](src/helioguard/demo/manifest.json), opens the research database read-only and starts with an empty temporary live ledger.

1. Choose **Explore a real forecast**. At 03 UTC on 7 August 2025 the model gave 79.2% against 69.8% for XRS persistence. Inspect the inputs and signed contributions.
2. Choose **Advance 24 hours**, **Advance to verification**, then **Reveal verified outcome**. The server waits for evidence to mature. Rewind to hide the outcome again. The globe or fallback map follows UTC daylight.
3. Compare the 2 August miss, then choose **See study results**. Both cases were selected after verification. Use the full audit to assess performance.

## Current status

| Core feature | Implemented | Remaining work |
| --- | --- | --- |
| 1. Live monitoring | SWPC GOES XRS capture, quality checks, gaps, source changes and age | Continuous receipt and correction coverage |
| 2. Multi-timescale analysis | Causal 15 min, 1 h, 6 h, 24 h and 72 h windows with 72 paired archive/SWPC checks | Agreement during strong activity and real delivery latency over longer periods |
| 3. M1.0+ probability | Historical forecasts and an opt-in, quiet-window experimental live workflow with matched persistence | Prospective skill and a wider activity range |
| 4. Configurable risk | Ordered policy thresholds and a four-fold interactive warning-policy preview | Approved burden limits and independent confirmation |
| 5. Explainable AI | Signed model effects and a deterministic, replay-gated forecast briefing | Grounded external model evaluation |
| 6. Calibration | Sigmoid mapping, reliability bins and historical intervals | Transfer to new activity regimes |
| 7. Quiet-to-active analysis | First-onset cohorts, lead and false episodes | More independent events and improved warning skill |
| 8. Backtesting and replay | Two guided cases, custom replay, server-gated outcomes, Cesium and 2D map | Wider device and accessibility checks |
| 9. Evaluation | Chronological comparisons, paired calendar blocks and independent-satellite checks | Independent confirmation under a frozen protocol |
| 10. History and alerts | SQLite attempts, clock-gated verification revisions and live probability history | Mature prospective outcomes and notification validation |

## Scientific evidence

The GOES-18 development grid spans 15 September 2022 through 31 December 2025 UTC. It contains **28,896 hourly issues**, **27,816 verified research labels** and **1,678 distinct qualifying onsets**. Observation delivery was reconstructed with a four-minute delay. Archived SWPC editions stand in for historical reporting availability. Original receipt times are unknown.

The calibrated nine-feature logistic model was chosen by a predeclared simplicity tolerance. The August–December 2025 development audit scored **3,383 matched hours**, including 1,467 positives and 151 distinct onsets. Forecast windows overlap.

| Measure | Development audit |
| --- | --- |
| Brier score, lower is better | 0.18098 selected · 0.21115 XRS persistence · 0.25444 training climatology |
| Brier skill against training climatology | 0.2887 |
| ROC AUC / average precision | 0.7983 / 0.7146 |
| Recall / precision / false alarm ratio at 0.35 | 85.00% / 64.08% / 35.92% of positive predictions were false alarms |

The sigmoid improved decision-block losses. Its later Brier difference from raw was −0.00034 with a weekly 95% interval from −0.00481 to +0.00420. The added benefit remains uncertain. At 72 h of quiet the model detected **0 of 4 reachable first onsets** out of 13 first events, with two false episodes. These cases cannot establish a reliable transition policy. All **4,344 hours of January–June 2026 remain sealed**.

## Forecast design

```mermaid
flowchart LR
    A["GOES observations and receipt clocks"] --> B["Issue-time snapshot and quality gate"]
    B --> C["Causal XRS windows"]
    C --> D["Compatible model or abstention"]
    D --> E["Versioned SQLite forecasts and signed effects"]
    F["SWPC reports and revisions"] --> G["Mature verification"]
    G --> H["FastAPI cursor checks"]
    E --> H
    H --> I["React dashboard and replay"]
```

The historical study separates training, selection, calibration, decision and development audit. Experimental live scoring uses a separate model identity tied to the source comparison and checks the quality, source and availability of current observations before scoring. [Architecture](docs/ARCHITECTURE.md) · [Forecast methods](docs/FORECAST_METHODS.md).

## Local development

Run these commands from the repository root.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[data,science,test]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn helioguard.api:app --host 127.0.0.1 --port 8000
```

### macOS or Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[data,science,test]"
.venv/bin/python -m pytest -q
.venv/bin/python -m uvicorn helioguard.api:app --host 127.0.0.1 --port 8000
```

Open the [interactive API documentation](http://127.0.0.1:8000/docs) once the server is running. To run just the fixture-backed science tests, use `-m pytest -q tests/science` with your virtual-environment Python.

| Route | Response |
| --- | --- |
| `GET /health` | Liveness check with `{"status":"ok"}`. |
| `GET /api/v1/cases/{slug}` | Pinned forecast, persistence and issue-time trace. A verified outcome requires `view=scored` and an eligible `as_of` timestamp. |
| `GET /api/v1/info` | Project metadata and configured forecast horizon. |
| `GET /api/v1/status` | Runtime component readiness. The current service reports `not_initialized` for science components. |
| `POST /api/v1/upload-forecast` | Score one or more operational GOES-18 NetCDF files when local upload scoring is enabled. |
| `GET /openapi.json` | Machine-readable API schema. |

The default API configuration needs no credentials. For local overrides, copy [`.env.example`](.env.example) to `.env` in the repository root. Environment variables take precedence. `HELIOGUARD_FEATURE_WINDOWS_MINUTES` takes a JSON array of minutes.

### Run NOAA monitoring from source

Run these commands from the repository root after the Python setup.

```powershell
.\.venv\Scripts\python.exe -m helioguard.service.live --poll-seconds 60
```

In a separate terminal, build the frontend and start the API against the default monitoring ledger.

```powershell
npm --prefix frontend ci
npm --prefix frontend run build
$env:HELIOGUARD_WEB_ROOT = "frontend/dist"
$env:HELIOGUARD_REPLAY_CONTEXT_HOURS = "168"
.\.venv\Scripts\python.exe -m uvicorn helioguard.api:app --host 127.0.0.1 --port 8000
```

This default workflow records observations and monitoring attempts as `live-goes-xrs-v0`. Open history from the Live page. [Live monitoring](http://127.0.0.1:8000/live) · [Dashboard setup and browser test](frontend/README.md) · [Reproduce the archive](docs/GOES_ARCHIVE_DEVELOPMENT.md#reproduce-and-inspect)

### Score local NOAA files

Build the dashboard and start the local demo from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[upload]"
npm --prefix frontend ci
npm --prefix frontend run build
.\.venv\Scripts\python.exe scripts\run_judges.py --open
```

For subsequent starts, run only the last command. Keep that one terminal open. The launcher checks the pinned model and opens the dashboard in your default browser. Use the printed URL (normally `http://127.0.0.1:7188/live`, with an available port substituted if busy). Older tabs can point at a different model or API. No separate Vite or Uvicorn command is needed. Press Ctrl+C to stop the server and collector.

On **Live**, choose **Upload NOAA files**. Select three consecutive daily [GOES-18 operational XRS NetCDF files](https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes/goes18/l2/data/xrsf-l2-avg1m/) together, add them individually or drop them on the picker. Extract ZIP archives first. Check the listed filenames, then choose **Run historical forecast**. Choose **Clear files** between examples. The form accepts daily or annual files, including duplicate-download suffixes such as `(1)`, with up to eight files totaling 48 MiB.

The model scores the latest reconstructed hourly issue when the inputs supply enough usable XRS-B history and the issue is after the model's July 31, 2025 UTC cutoff. The response includes the forecast window, input coverage, model drivers, file hashes, and the fitted model's identity and timestamp. Uploads run independently of the live forecast ledger.

### Run experimental GOES-18 forecasts

The same launcher starts the NOAA collector alongside the dashboard. It uses the refit and source-compatibility report pinned in `configs/demo-model/` and writes to a separate local live ledger. When the model can score the input, **Explainability** shows the drivers for the saved forecast. Select **Try a past day** and choose a date in **Forecast DNA** to compare eligible historical readings. The first live issue needs a successful NOAA collection and sufficient usable history. If the model withholds a probability or the sealed snapshot is unavailable, the comparison will be unavailable. Uploads do not replace the saved live issue. The Live tab also shows the reason when data quality or applicability checks withhold a probability.

### Data, model artifacts and tests

For the guided cases use the bundled read-only checkpoint above. The full dataset, fitted model directory and mutable ledger are separate local outputs. To reproduce the research run, use a **separate clean checkout** with CPython 3.12.5, the [pinned environment](configs/science/phase3-constraints.txt). Validate the source locks, run the edition study and campaign, then check `experiments/outputs/phase3-v1/artifact.json` against `artifacts/phase3/goes18-research-4e5f108087050724/manifest.json` and its model digest. Stop on mismatches. Never overwrite the reference run or import protected outcomes.

For frontend verification after `npm --prefix frontend ci`, run the following from the root. Before the last command, start `python scripts/demo.py --port 8000` in a second terminal with the virtual environment active, or set `HELIOGUARD_SMOKE_URL` to the address printed by an existing demo. The test uses Edge or a configured Chromium browser.

```powershell
npm --prefix frontend test -- --reporter=dot --maxWorkers=3
npm --prefix frontend run build
npm --prefix frontend run test:demo
```

See [browser configuration](docs/DEMO.md#source-and-package-checks) and [runtime smoke tests](frontend/README.md#tests).

## Team and project history

Suyash, Sidhesh, Venkatesh, and Simra developed the HelioGuard prototype before StarForge. The pre-event prototype included historical replay and experimental live forecasts from NOAA GOES-18.

Suyash worked on forecasting and integration. Sidhesh contributed GOES ingestion and the Cesium replay globe. Venkatesh contributed the API and SQLite forecast ledger. Simra contributed the dashboard.

Record StarForge build contributions against the recovered baseline using the release commit, owner, evidence and acceptance outcome. The Phase 5 board documents planned work and the checks on the recovered prototype. [Attribution and release checklist](docs/team/INTEGRATION_PLAN.md#integration-checkpoints)

## Repository map

| Path | Contents |
| --- | --- |
| [`src/helioguard/`](src/helioguard/) | FastAPI service, settings, and Python research modules. |
| [`tests/`](tests/) | API, configuration, and fixture-backed science tests. |
| [`frontend/`](frontend/) | Dashboard, API adapter, replay globe and browser smoke test. |
| [`docs/`](docs/) | Research, design decisions, and demo instructions. |

## Project documents

| Topic | Documents |
| --- | --- |
| Project and demo | [Project scope](docs/PROJECT_SCOPE.md) · [Demonstration guide](docs/DEMO.md) |
| System design | [Architecture](docs/ARCHITECTURE.md) · [Architecture decisions](docs/decisions/README.md) |
| Forecasting and evidence | [Data and features](docs/DATA_AND_FEATURES.md) · [Forecast methods](docs/FORECAST_METHODS.md) · [Experiment log](docs/EXPERIMENT_LOG.md) |
| Phase 5 collaboration | [Contracts](docs/team/CONTRACTS.md) · [Dependency handoffs](docs/team/DEPENDENCIES.md) · [Suyash](docs/team/prompts/PHASE5_SUYASH.md) · [Venkatesh](docs/team/prompts/PHASE5_VENKATESH.md) · [Sidhesh](docs/team/prompts/PHASE5_SIDHESH.md) · [Simra](docs/team/prompts/PHASE5_SIMRA.md) |
| Attribution | [Third-party notices](THIRD_PARTY_NOTICES.md) |
