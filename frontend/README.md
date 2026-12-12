# HelioGuard dashboard

React and TypeScript dashboard for live GOES monitoring, forecasting, replay, explanations and verification. Development and production default to the same-origin HTTP adapter. Synthetic fixtures are an explicit demo mode.

## Local development

Use Node.js 20.19+ on the 20.x line or Node.js 22.12+. From the repository root, start the API in one terminal and the frontend in a second.

```powershell
.\.venv\Scripts\python.exe -m uvicorn helioguard.api:app --host 127.0.0.1 --port 8000
```

```powershell
cd frontend
npm ci
npm run dev
```

Vite proxies `/api` and `/health` to port 8000. Set `HELIOGUARD_DEV_API_TARGET` in the frontend shell when testing a backend on another port. For deployments with independent origins, set `VITE_HELIOGUARD_API_URL` and allow the exact dashboard origin using `HELIOGUARD_ALLOWED_ORIGINS` as a JSON array on the API.

Open [the Live view](http://localhost:5173/live). To start the offline presentation, set `VITE_HELIOGUARD_DATA_MODE=fixture` before launching Vite or building. In PowerShell use `$env:VITE_HELIOGUARD_DATA_MODE = "fixture"`. Fixture screens identify their data as synthetic.

## Serve the production build

```powershell
npm --prefix frontend ci
npm --prefix frontend run build
$env:HELIOGUARD_WEB_ROOT = "frontend/dist"
.\.venv\Scripts\python.exe -m uvicorn helioguard.api:app --host 127.0.0.1 --port 8000
```

FastAPI serves the compiled dashboard, direct navigation paths, scientific API and static assets on one origin. The build includes `dependency-licenses.md`. The API and live collection process use `HELIOGUARD_LEDGER_PATH`, defaulting to `data/processed/helioguard.sqlite3`.

## Data and page behavior

- **Live** polls the internal API every minute while the page is visible. Choose a 15-minute, 1-hour, 6-hour, 24-hour or 72-hour window. It shows the latest usable XRS-B sample separately from the forecast input. The chart keeps gaps and source switches, and uses each sample's latest eligible revision.
- **Replay** accepts a run and two UTC timestamps. The Live page links to the latest issue's history, and the archive audit can be opened with the documented run and window. The server limits each read to its configured context window (72 hours by default) and the response only includes records visible at the cursor. Click **Request scored results** for mature outcomes. The Cesium globe opens automatically with NASA's Blue Marble basemap. It previews daylight at page load until a replay is selected, then follows the UTC cursor. Drag or use the arrow keys to rotate and select **Reset view** to recenter. [Archive run](../docs/GOES_ARCHIVE_DEVELOPMENT.md#reproduce-and-inspect) · [Image credit](../THIRD_PARTY_NOTICES.md)
- **Verification** accepts a run ID. Known runs can return pending evidence with unavailable counts. Unknown runs return HTTP 404. The page identifies development and frozen-test evidence.
- **Explainability** shows signed grouped contributions on the model's raw score scale and separately displays the event probability when available. The live collector can publish an unavailable attempt with a reason while evidence and model promotion are pending.

## Tests

```powershell
npm --prefix frontend test
npm --prefix frontend run build
```

For the real-browser smoke, capture live data and import the archive replay as described in the root setup and GOES data guide. Run the built service, then execute `npm --prefix frontend run test:browser`. By default the test uses installed Microsoft Edge at `http://127.0.0.1:8000`. Set `HELIOGUARD_SMOKE_URL` for another origin and `HELIOGUARD_BROWSER_PATH` for a different installed compatible browser. The test checks real data, live history, pending and unknown verification, archive replay, pagination, a narrow viewport, and the automatically displayed globe. [Root setup](../README.md#demo-the-integrated-application) · [Archive setup](../docs/GOES_ARCHIVE_DEVELOPMENT.md#reproduce-and-inspect)
