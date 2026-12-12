# HelioGuard judging demo

For StarForge’s one-minute setup, six-minute presentation and demonstration, and three-minute Q&A, use the [Phase 5 run of show](team/INTEGRATION_PLAN.md#judging-run-of-show). The three-minute walkthrough below is the condensed offline path.

## Start offline on Windows

1. Extract the entire HelioGuard-Windows-x64.zip. Keep the _internal directory beside HelioGuard.exe. Allow at least 500 MB free in the temporary directory.
2. Open HelioGuard.exe. Wait for the research checkpoint to unpack. If your browser does not open, copy the local address from the console.
3. Keep the console open. To stop the server, press Ctrl+C in the console. The app listens only on this computer. The offline build uses an empty temporary live ledger. It requires no Python installation, internet, model download or credentials.
4. Rehearse with networking disabled. On a browser without WebGL, use the shaded daylight map. The external source links need internet. Use a normal online deployment with the NOAA collector for current readings.

If the kit includes the four-fold warning preview, open **Verification → Warning policy research preview** to compare thresholds, confirmations, cooldowns and renewal. Use **Live** on the online workstation for the current experimental probability and provenance. [Experimental collection and source setup](EXPERIMENTAL_LIVE.md#run-the-online-workflow).

If the default Windows temp drive is low on space, choose an empty folder on a drive with at least 500 MB free, point `TEMP` and `TMP` to it for the current PowerShell session, and launch `HelioGuard.exe` from that session. Close the app with Ctrl+C so it can clean up the unpacked checkpoint.

## Three-minute walkthrough

- **0:00–0:25** Open **Explore a real forecast**. Ask whether a new M1.0+ flare will begin in the next 24 hours. Explain that this is a historical reconstruction.
- **0:25–1:20** At 03:00 UTC on 7 August 2025 the model gave 79.2% and XRS persistence gave 69.8%. Background and recent activity raised the raw score. Select **View readings** to inspect the six-hour trace and input cutoff. The final minute closed four minutes before issue.
- **1:20–2:05** Select **Advance 24 hours**, **Advance to verification**, then **Reveal verified outcome**. The M3.9 flare began at 10:40 UTC. Verification became eligible at 00:00 UTC on 12 August. Point out that the globe now shows the onset time. Daylight matters for HF radio absorption. The map cannot show outage severity.
- **2:05–3:00** Compare the 2 August case. At 20:00 UTC the model gave 29.0%, below the study’s 35% threshold. An M2.9 flare began at 13:50 UTC on 3 August. Select **See study results**. Brier score was 0.181 versus 0.211 across 3,383 overlapping hours. The 72-hour quiet audit missed all four reachable first events. Live validation remains open.

## Evidence boundaries

These two cases illustrate one above-threshold event and one miss. They were selected after verification. The matched historical audit, including 151 distinct onsets, is the basis for the comparison. The 35% cut is illustrative for single forecasts. The quiet audit requires two consecutive qualifying hours and a separate event-matching rule.

The archive estimates observation arrival four minutes after each bucket closes. Event availability uses preserved SWPC editions. Review waits for the forecast window and both daily editions. Original receipt times are unknown. The first half of 2026 remains sealed. [Forecast results and limitations](RETROSPECTIVE_RESULTS.md).

Before presenting, confirm the assigned problem statement and disclose pre-existing project work according to the organiser’s rules. Rehearse on the actual judging laptop.

## Source and package checks

- With the project installed, run `python scripts/demo.py --port 8010` after building the frontend. From another terminal set `HELIOGUARD_SMOKE_URL` to `http://127.0.0.1:8010` and run `npm --prefix frontend run test:demo`. This uses Edge by default. Set `HELIOGUARD_BROWSER_PATH` for a different Chromium executable.
- To build a Windows x64 ZIP, use 64-bit Python, install `pyinstaller==6.22.3` in your build environment and run `python scripts/build_demo.py` after the frontend build. Find the package under `experiments/outputs/portable`. The offline launcher uses an isolated empty live ledger. The collector is a separate online workflow.
- To regenerate the checkpoint, reproduce the frozen study and write its artifacts, then run `python scripts/export_replay.py` from the repository root. It rejects changed scientific inputs and verifies the stored probabilities against the audit export. The package contains the named research stream, verification, forecasts, label revisions and case evidence. [Study reproduction instructions](RETROSPECTIVE_RESULTS.md#reproduce-and-replay).
- The guided cases are `/replay` and `/replay?case=aug-02`. Open `/replay?custom=1` to choose a different run. On a workstation with the separate Q2 archive loaded, the [May observation-only replay](http://127.0.0.1:8010/replay?run=goes18-2024q2-development-v1&start=2024-05-09T12%3A00%3A00Z&end=2024-05-10T12%3A00%3A00Z) has a synchronized globe but no model forecasts. Q2 is outside the portable package.
