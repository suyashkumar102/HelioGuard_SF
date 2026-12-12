# HelioGuard architecture

## Current system

Three distinct paths share issue IDs, UTC clocks and versioned evidence. The deployed local prototype is FastAPI, SQLite and React. The second row can run entirely offline.

| Path | Implemented flow | Planned change and stop condition |
| --- | --- | --- |
| Research | Locked NOAA XRS + SWPC editions → `data/edition_study.py` → `features/temporal.py` → `evaluation/campaign.py` → `models/research_bundle.py` → `service/research.py`. Fit, selection, calibration, decision and development audit are time ordered. | Start from saved forward folds. Reserve independent transition support and publish candidate comparisons to fresh run directories. Keep the audited model available and the H1 2026 test sealed. |
| Demonstration | `scripts/export_replay.py` packages a verified SQLite subset. `service/cases.py` reads the digest-checked `demo/research.xz`. `api.py` returns a pinned case with matched XRS persistence. React `CaseReplay.tsx` advances the cursor and synchronizes `EarthDaylight.tsx` or the 2D fallback. | Keep both cases available without credentials, model loading or internet. Only explicit scored review after the server gate may reveal an event. A rewind clears results. |
| Online | `service/live.py` collects SWPC receipts each minute and issues at most once per UTC hour. `models/live_transfer.py` binds a separate experimental identity to the pinned archive model and its GOES-18 transfer report. The issuer checks causal receipt, source, coverage, age, feature availability and recent strong activity. `service/prospective.py` can attach settled daily outcomes at measured receipt clocks. | Continue collecting prospective outcomes. Test active-regime agreement before expanding eligibility. The experimental path never produces advisories. |

The service layer owns every visibility decision. The client may narrow the view. An issue-time explanation attributes raw log odds. Historical reliability and verification are separate evidence with their own availability. The local briefing filters allowed facts before deterministic rendering. The briefing has no write path to features, probabilities, outcomes or policy.

Paths above are relative to `src/helioguard/` for Python packages and the repository root for scripts. [Forecast methods](FORECAST_METHODS.md) · [Data and feature design](DATA_AND_FEATURES.md).

## Phase 5 integration boundaries

```mermaid
flowchart LR
    NOAA["NOAA receipts and archive editions"] --> Receipt["Venkatesh · receipt capture and cutoffs"]
    Receipt --> Model["Suyash · causal features and versioned model"]
    Model --> Issuer["Venkatesh · source-compatible issuance or abstention"]
    Receipt --> Verify["Mature event verification and revisions"]
    Issuer --> API["SQLite ledger and FastAPI v0"]
    Verify --> API
    Replay["Pinned offline replay and development evidence"] --> API
    Briefing["Scoped briefing fact selection and validation"] --> API
    API --> Product["Simra · forecast, replay and study views"]
    Scene["Sidhesh · local simulation clock and Three.js"] --> Home["Simra · Home shell and navigation"]
```

The planned scene uses an illustrative clock for solar eruptions, CME-like ripples and magnetosphere behavior. Pause and the 1x, 10x and 100x controls operate on that clock. Forecast horizons, receipt clocks, and replay maturity come from the service. The Home shell mounts the scene as a distinct component and controls page layout. The replay daylight globe stays in the product workstream.

Suyash hands Venkatesh immutable model and evidence packages. Venkatesh manages compatibility checks, scheduled writes, prospective verification and read contracts. Keep previewed thresholds read-only. A decision-approved internal alert path records scoped episodes, with public delivery disabled. The local briefing remains available offline. A future Adaption plan can enter through the evidence validator after rights, blind evaluation and authorization gates. [Owner files](team/OWNERSHIP.md) · [Contract samples and invariants](team/CONTRACTS.md) · [Checkpoints and rollback](team/INTEGRATION_PLAN.md)

## Original design and trade-offs

The sections below preserve the original alternatives and proposed records. Current executable contracts and release decisions above take precedence.

The original design uses GOES observations and runs on a CPU. Model promotion depends on compatible observations, comparable baselines, measured reliability and replay integrity. [Data feasibility](DATA_AND_FEATURES.md) · [Forecast verification](FORECAST_METHODS.md) · [Experiment log](EXPERIMENT_LOG.md).

## Candidate designs

| Design | Feasibility and scientific trade-off | Design decision |
| --- | --- | --- |
| Full-disk GOES XRS and as-of flare history with logistic and a shallow booster | Low CPU cost, straightforward live inputs and honest explanations. Global X-ray flux limits advance information on emerging regions. | Primary. Compare simple and nonlinear fits at equal coverage. |
| Logistic or empirical persistence/climatology on the verified subset | Simple to reproduce and explain. Loses model capacity or input coverage. | Fallback. Serve a separately validated reduced-input artifact only for its approved availability state. When even that state is unsupported, show the observation and forecast-availability reason, and use a labeled frozen replay for the demonstration. |
| GOES with public magnetic or region summaries | Might improve first-event forecasts. Adds region identity, observation latency, product/data availability and generalization issues. | Optional paired comparison with a GOES-only model on identical complete support. |
| Transition-aware hybrid or SDO sequence model | May add lead if signals generalize. Adds event scarcity, more difficult calibration, and potentially significant data/compute cost. | Build transition features within the primary feature path first. Consider a hazard or sequence model only after it passes the gates in [forecast methods](FORECAST_METHODS.md). |

## Forecast paths

```mermaid
flowchart LR
    Archive[Versioned historical XRS] --> Normalize[Provider normalization and quality flags]
    Live[NOAA XRS polling and first-seen capture] --> Normalize
    Normalize --> Obs[Observation snapshots]
    Catalog[Versioned flare reports] --> Events[As-of event history]
    Catalog --> Labels[Independent matured outcome labels]
    Obs --> Features[Shared point-in-time feature builder]
    Events --> Features
    Features --> Training[Chronological fits and validation]
    Labels --> Training
    Training --> Bundle[Verified model and calibrator bundle]
    Features --> Runner[Live or replay issue runner]
    Bundle --> Runner
    Runner --> History[Immutable forecast and advisory records]
    Labels --> Verify[Outcome matching and score summaries]
    History --> Verify
    Verify --> API[FastAPI read endpoints]
    History --> API
    Obs --> API
    API --> UI[Live and replay dashboard]
```

Keep the outcomes join outside the serving feature builder. Training sees only features computed with its issue cutoff and labels matured within its fit period. A single parameterized runner takes a provenance-tagged input snapshot and issue time so both paths can be checked against the same fixture.

## Runtime and replay

1. **Ingest.** Record immutable provider payload/checksum, fetch start and completion, observation first-seen time, source and sensor identity. Warm-start from the seven-day feed and deduplicate overlapping refreshes. Keep one-minute normalized inputs and explicit gaps. Keep polling, timeout, backoff and stale-rejection policy independent of browser traffic. Source and coverage policy are part of the feature manifest. [Data and feature design](DATA_AND_FEATURES.md).
2. **Issue.** Use an independent, single-writer scheduled CLI or process. Start with an hourly UTC forecast grid, with a separately configurable observation refresh. Keep nominal grid time for scheduling, the input cutoff for reproducibility, and the actual published UTC issue time for the live target window. Schedule with a measured input lag, mark or skip issues outside tolerance, and use the actual issue time when assessing live outcomes and lead. Historical hourly comparisons use a nominal issue time with a declared availability/processing-lag assumption. Use an idempotent key for mode, run, grid time and artifact/policy selection. HTTP becomes a bounded read path with optional user-triggered offline replay selection.
3. **Store.** Use Parquet or similarly documented files for large normalized observations and offline prediction tables. Start with SQLite and a single writer for structured forecast, advisory, and verification records, with transactions and bounded retries. Consider WAL when read/write contention warrants it, using a SQLite build that includes relevant fixes. Change to PostgreSQL when multiple writers, hosts, tenancy, or deployment needs justify a database service. Keep repository queries behind small module functions. [SQLite WAL behavior](https://www.sqlite.org/wal.html) · [PostgreSQL transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html).
4. **Promote artifacts.** Persist a manifest with data and split IDs, dependency versions, target definition, feature order, preprocessing and quality-policy versions, trained/calibrated date and checksum. Include a representative input and expected score to detect mismatches on load. Prefer explicit logistic coefficients, preprocessing parameters and calibrator parameters for simple fits or a native LightGBM model file. Joblib remains reasonable for trusted project-generated sklearn objects with a pinned environment. Load a known manifest at startup and make the active bundle switch atomic. [scikit-learn persistence](https://scikit-learn.org/stable/model_persistence.html) · [LightGBM Booster](https://lightgbm.readthedocs.io/en/stable/pythonapi/lightgbm.Booster.html).
5. **Verify and replay.** Log outcomes as separately versioned pending, matched, or unverifiable records. A prospective archive replays originally issued forecasts and real availability logs. A frozen hindcast uses a point-in-time reconstruction and model, calibration, and policy information cutoffs before the replay issues. Later computation is recorded separately. Illustrations using artifacts fitted with information from after the issue carry an explicit retrospective model-vintage label and stay outside final scores. A reconstructed availability assumption is visible. The query layer truncates observations, alerts and outcome markers to the as-of cursor and exposes later verified outcome only in the explicit scored/post-event view.

```mermaid
sequenceDiagram
    participant Capture as Observation capture
    participant Runner as Versioned issue runner
    participant History as Forecast history
    participant Verify as Outcome verifier
    participant API as Replay read endpoint
    Capture->>Runner: Snapshot and availability cutoff
    Runner->>History: Issue availability, model and policy in one transaction
    Verify->>History: Append settled outcome after horizon and coverage checks
    API->>History: Query replay run and cursor
    History-->>API: Issues and observations visible by cursor
    opt Scored view after outcome gate
        History-->>API: Verified outcome version and provenance
    end
```

## API and records

The API adapter validates record fields and response semantics against its schemas. The server enforces timestamp and visibility constraints before returning evidence. [Frontend API contracts](../frontend/src/api/types/contracts.ts) · [Server API](../src/helioguard/api.py).

The existing read surface includes liveness, info and status, plus `/observations`, `/forecasts`, `/forecasts/latest`, `/live-history/{run_id}`, `/cases/{slug}`, `/cases/{slug}/briefing`, `/replays/{run_id}`, `/verification/{run_id}`, and `/warning-preview` under `/api/v1`. The API owns evidence visibility and uses no-store responses for API reads. Bound history queries and chart windows, and keep server-defined source timestamps and provenance through polling. A successful response can describe an unavailable forecast. Browser polling with cancellation and controlled backoff remains the release path. Review wire changes with both the server and Zod contract owners.

## Proposed record contracts

| Record | Required fields |
| --- | --- |
| Observation | Source, product, satellite, band, sample time, first available time or documented reconstruction, flux, provider and derived quality flags, snapshot ID |
| Forecast | Forecast ID, mode, run ID, grid and actual issue time, horizon end, input cutoff, snapshot, latest sample, coverage, availability and reason, nullable probability, ordered risk and comparison baseline, artifact and policy versions |
| Artifact | Model, fitted transforms and calibrator, feature schema hash, run and split identifiers, fit and calibration end, dependency versions, signature fixture |
| Outcome | Forecast and label versions, pending/verified/unverifiable status, matched event IDs, first verification and later revision times |
| Advisory | Forecast ID, episode ID, rule version, trigger time, suppressed/delivered state and idempotency key |

## Risk levels and advisories

Use low, moderate, high and critical only for configured ordered cuts on an available, versioned forecast. Mark these as prototype advisory levels. Fit a default operating point on independent development predictions after calibration, based on declared cost and false-warning constraints. A binary cost rule can start with `c_false_alarm / (c_false_alarm + c_miss)` if costs and calibrated probabilities justify it. Optimize or illustrate additional tiers on development with support counts. Fixed thresholds are a reproducible sensitivity analysis. User-configured cuts are valuable for a preview, with rates calculated from a frozen validation set. TSS is a separate operating-point diagnostic.

An unavailable or stale state becomes an observation-quality flag separate from the advisory levels. Start with in-app advisory history and optional debounce or hysteresis validated on replay. Trigger on crossing or meaningful escalation, emit one stable key per rule and episode, suppress repeats or stale inputs, and persist retry state. Keep user threshold previews read-only and separate from the recorded policy.

## Scientific dashboard

| View | Design and validation |
| --- | --- |
| Live | Show the probability and named 24 h onset horizon, as-of timestamp, GOES data age, and quality/applicability. Show separate long and short bands on labeled log-scale axes with gaps, sensor switches, units and UTC rollover. |
| Replay | Use a keyboard-accessible scrubber on synchronized observation, probability/baseline and advisory panels. Hide outcomes past the cursor. Include a held-out success, miss, false warning and quiet control selected by a fixed rule. |
| Verification and explanations | Place reliability with bin support and event counts alongside out-of-time Brier skill, calibration periods and model comparisons. Use signed grouped contributions, explanation-scale text, and a tabular alternative. Show the reference and cohort when toggling model or quiet regime. |

The React/TypeScript views use bounded chart windows, show gaps, cancel stale requests, and expose the last successful update. Replay actions use keyboard-accessible controls. [Dashboard setup](../frontend/README.md).

## Runtime and research dependencies

FastAPI and SQLite carry the runtime API and ledger. The portable research model uses fitted parameters in JSON. NumPy, SciPy, scikit-learn, LightGBM and XGBoost support optional research. React and Zod drive the dashboard, with Three.js and Cesium in separate lazy visual paths. Use the current lockfile and offline static assets for a release. [Runtime dependencies](../pyproject.toml) · [Frontend dependencies](../frontend/package.json) · [Phase 5 workstreams](team/TASK_BOARD.md)
