# Phase 5 integration and judging plan

## Rollback and baseline

The recovered checkout started clean on `main` at `1952adb917462fea749bd04c2aa1ed084b2b2175`, matching its local `origin/main` tracking ref. The actual app is FastAPI and SQLite, React with a lazy Three.js Home scene and a separate Cesium replay globe. A current experimental bundle can be loaded from matching private pins. The recovered clone has no default live model artifact or warming ledger on a fresh checkout.

The orchestration pass saved a local, Git-ignored rollback directory under `experiments/outputs/phase5/checkpoint/`. Its contents are recovery files and pre-existing evidence. Each hash was computed on the local bytes.

| File | SHA-256 or revision | Use |
| --- | --- | --- |
| `helioguard-phase5-base.bundle` | `68a9d52c3e05d3acbb3ac9627ed914e1883c849dd69ab0a37c78f582fe185999` | Complete source history head `1952adb917462fea749bd04c2aa1ed084b2b2175`. `git bundle verify` and clone/head check passed. |
| Git-tracked `src/helioguard/demo/research.xz` | `fe17bcf3fc1d83b1f13ea530a9b2a72b6ead126818d271fcccdf4dde1241b89e` | Run `goes18-research-4e5f108087050724`, two pinned cases. |
| `HelioGuard-Phase45-Windows-x64.zip` | `c766a8209979863468f2b89c5bddf78fc099a8695d002ee3b30a7553542d4871` | Proven portable fallback from the previous release, verified against the copied bytes and launched from a fresh extraction. |
| `artifacts/phase3/goes18-research-4e5f108087050724/manifest.json` | `b3e4bb5fb61ee574c6cb82d952b6990baf717f124e4621c7b7075e621bd53931` | Parent bundle manifest. |
| `artifacts/phase3/goes18-research-4e5f108087050724/model.json` | `931c640b55912d5eceb54e3e6de85ecd085957044c0baf06189e4882703767f1` | Model stored alongside the manifest. |
| `experiments/outputs/p45-live/compatibility-v2.json` | `7383b0cae4b51886129f16613cd8494337ff0f32616c22235bb478392ed272ff` | GOES-18 SWPC quiet transfer evidence. Verified with the existing loader and the two model files. |
| `experiments/outputs/p45-warning/v2/report.json` | `ad8157cb89c64a53ed62435d07d5b6327c6758d50cb2698a980bc27d9304f32d` | Optional, read-only four-fold preview. |

**Restore.** In a fresh empty directory, run `git clone <checkpoint-directory>/helioguard-phase5-base.bundle helioguard-fallback` and `git -C helioguard-fallback rev-parse HEAD`. Check the expected SHA, install dependencies using [the README](../../README.md#local-development), build the frontend and run `python scripts/demo.py --no-browser`. For the packaged fallback, extract the complete ZIP, keep `_internal` beside the executable, and start it with the [offline instructions](../DEMO.md#start-offline-on-windows). Keep at least 500 MB free for the launch. To recover experimental scoring, copy the four optional private files to matching paths in the restored checkout with their exact hashes and follow [the live forecasting overview](../../README.md#run-experimental-goes-18-forecasts). Recovering past mutable predictions would require a consistent SQLite backup and its associated receipts. Use a fresh ledger for a fresh live session.

| Baseline check | Observed in the recovered workspace |
| --- | --- |
| Python and offline archive integrity | 128 tests passed. The offline script checked both probabilities and maturity gates, digest rejection and isolated ledger startup. |
| TypeScript, Vitest and production build | 59 tests in eight files passed. The build passed with bundle-size warnings, including about 646 kB for the legacy chunk and 3.88 MB for the lazy replay globe before gzip. Frontend dependencies came from a local checkout with an identical lockfile. |
| Source and rollback archive in Edge | Both passed the offline smoke with external requests blocked. Checked both case scores, time/maturity gates, rewind, study, narrow view, Cesium and forced 2D fallback. |
| Home at 1366×768 and 390×844 | Current canvas and all four controls rendered in local Edge. Intro capture showed orbit/hero overlap on desktop and outer-body legibility limitations on narrow view. The smoke used headless software WebGL. Judge-laptop performance remains to measure. |
| Live compatibility | Existing loader recreated `goes18-research-4e5f108087050724-history_logit-swpc-7383b0cae4b5` with quiet-only experimental GOES-18 scope. The saved online results and parity evidence are pre-existing. |

## Working branches

Use your own checkout from the shared base. Coordinate one Phase 5 integration branch `codex/phase5-integration`. Recommended card branches are `codex/phase5-suyash-science`, `codex/phase5-venkatesh-runtime`, `codex/phase5-sidhesh-solar-scene` and `codex/phase5-simra-product`. Owners can open smaller draft PRs for card slices. Keep contract changes and scene extraction narrow and merged early after consumer review. Merge owner cards with evidence. Keep newly fitted, activated or provider-dependent paths opt-in until the corresponding check passes.

## Integration checkpoints

Run the first sync once everyone is on the shared base, then sync every **45 minutes** during the build. Each owner reports a commit, tested evidence, current blocker and the next cross-owner dependency. At the last two syncs, rehearse on the judging laptop and freeze the demonstrable build. Time boxes are team planning choices.

| Checkpoint | Owners and evidence to accept | Fallback if evidence is incomplete |
| --- | --- | --- |
| G0 · Source and immutable cases | Suyash, B5 and U4 verify source SHA, archive/ZIP, offline tests, artifact scope and the final-test access boundary. All owners confirm branch and fixtures. | Use the preserved source bundle and Windows kit. |
| G1 · Contract and scene mount | R1 and U1 land the C4 mount. B1/B2, M1/M4 and U2/U3 exchange pinned receipts, v0 and candidate examples. U5/M5/B4 exchange bounded intents and rubric. | Use baseline HTTP and scene or static fallback. Run labeled fixtures in test mode. |
| G2 · Forecast and policy decision | M1–M4/B1–B3 review matched support, regime parity, independent calibration, warning burden and quiet event support. Make separate decisions for research, transport and any live enablement. | Retain incumbent quiet-only scope, observed monitoring or abstention and research preview. |
| G3 · Optional briefing | M5/B4/U5 verify corpus eligibility, authorization, blinded criteria, raw failures and adapter offline behavior before provider activation. | Use deterministic local rules, with recorded no-run status where appropriate. |
| G4 · Integrated release candidate | B5/U4/R4 run source and extracted package smoke, all feature owners test handoffs, and Suyash checks claims across all ten product features. Check true receipt-backed live if permitted or demonstrate genuine abstention. Measure frame times and setup. | Disable failing optional capabilities or use the preserved demonstration kit. |
| G5 · Freeze and rehearse | Lock release commit, hashes, enabled scopes, judged laptop, and 1/6/3 timings. Run two cold starts from the extracted kit and a disconnected rehearsal. Each owner signs their evidence and attribution. | Switch to rollback ZIP before the demo and use the original cases and study summary. |

Rerun `python -m pytest -q`, `python scripts/check_offline.py`, `npm --prefix frontend test`, `npm --prefix frontend run build`, and [the existing browser smoke against the deployed candidate](../DEMO.md#source-and-package-checks). Use real HTTP for team acceptance. The collector’s fixture/live tests and the offline smoke are separate checks. Test before, at and after horizon and maturity. B5 records fresh package digest and startup time, R4 records measured frame times, and U4 records wall-clock rehearsal timing. If the API is unstable, use the frozen offline launcher without sharing the failed ledger. Preserve event credits by recording base/finish commits, actual work done during the event, author, test evidence, reused materials, and accepted claims.

## 12-hour release clock

Start the clock when QuartetOps begins the timeboxed build. Use the [release scope](TASK_BOARD.md#12-hour-release-scope) to choose the work that enters the judge build. Keep the 45-minute integration syncs short and reserve the final three hours for the candidate and rehearsal.

| Elapsed | Milestone | Exit criteria |
| --- | --- | --- |
| H0–H1 | Establish a working common base | Confirm the offline kit launches on the judging laptop. Lock the existing v0 wire shapes, the Sidhesh–Simra mount seam and the two-case route. Start NOAA capture and the science input inventory in parallel. |
| H1–H3 | Build the narrow paths | Exercise both forecast and abstention views with approved samples. Run the single-clock controls with the current renderer. Confirm the locked development inputs by H3. If they are missing, use the verified incumbent and prior audit evidence for the release. |
| H3–H6 | Finish owner slices and assemble | Exchange Suyash’s evidence packet, Venkatesh’s real-response examples, and Sidhesh’s scene with Simra’s Home composition. At H6, exercise one integrated build through Home, replay and study. Use the existing v0 and preview paths if new integrations are late. |
| H6–H9 | Test and freeze | Run changed-area and full regression checks, real HTTP smoke and a measured laptop scene pass. Fix regressions and simplify slow effects. At H9 Suyash locks an accepted candidate or selects the verified fallback. |
| H9–H11 | Package and rehearse | Verify the archive hash, two extracted cold starts and a disconnected run. Rehearse the 1/6/3-minute format with timing, attribution, actual forecast or abstention, and the fallback route. |
| H11–H12 | Final buffer and delivery | Use the hour for release blockers or a second timed rehearsal. Deliver the locked build, fallback location, scope and evidence. |

Treat a blocked fresh forecast as acceptable only when the UI shows the real source or eligibility reason. Accept a new science claim only with a dated matched result and its limitations. Use the measured quality tier for the scene. If the integrated build misses a release gate, run the preserved kit and present only verified additions.

## Judging run of show

The team-provided schedule is **one minute setup, six minutes presentation and demonstration, three minutes for questions**. Scores and criteria are in the [board](TASK_BOARD.md#judging-priorities). Setup and Q&A clocks are separate.

| Elapsed | Presenter | Action and evidence |
| --- | --- | --- |
| Setup 0:00–1:00 | Venkatesh and Simra | Start the extracted offline kit or attach to the rehearsed local instance. Open Home and Live in separate tabs. Have Verification and the offline fallback ready. |
| Demo 0:00–0:45 | Suyash | Name the 24 h full-disk onset question and why a reliable number matters for HF/radio preparation. Disclose the pre-existing prototype and name the build changes backed by evidence. |
| Demo 0:45–1:20 | Sidhesh | Show the Sun and Earth scene, its simulation badge, and Pause → 10x briefly. Describe simulated time and local effects, then hand off to **Explore a real forecast**. |
| Demo 1:20–2:45 | Simra | Show 7 August forecast and persistence, read one signed driver, advance to outcome maturity and reveal M3.9. Show daylight context and rewind. |
| Demo 2:45–3:30 | Venkatesh | Present experimental Live and genuine source/receipt evidence when eligible. When unavailable, show the actual reason and switch to the offline history and verification path. |
| Demo 3:30–4:45 | Suyash | Show the held-out development audit against persistence, historical reliability, the 2 August miss and 72 h quiet limits. Discuss Phase 5 assessment only if evidenced. |
| Demo 4:45–5:30 | Simra | Compare warning burden and recall with a read-only scenario. Show a grounded briefing and its actual provenance if it fits the time. |
| Demo 5:30–6:00 | Suyash | Close with measured reliability of the prototype and the value and limitations of the decision aid. Keep this interval as a timing buffer. |
| Q&A 0:00–3:00 | All | Suyash owns leakage, baselines, quiet results and adaptation evidence. Venkatesh owns clocks, failures and alerts. Sidhesh owns rendering and performance. Simra owns user interpretation, accessibility and demo evidence. |

The current release facts are historical development and experimental receipt evidence. Live probability is about the next 24 h onset horizon. The daylight map provides HF context. The landing visuals are illustrative. Support, uncertainty and warning burden travel with their claims.
