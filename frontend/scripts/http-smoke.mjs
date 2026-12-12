import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const origin = new URL(process.env.HELIOGUARD_SMOKE_URL ?? "http://127.0.0.1:8000").origin;
const configuredBrowser = process.env.HELIOGUARD_BROWSER_PATH;
const browser = await chromium.launch({
  ...(configuredBrowser ? { executablePath: configuredBrowser } : { channel: "msedge" }),
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
page.setDefaultTimeout(25_000);
const pageErrors = [];
page.on("pageerror", (error) => pageErrors.push(error.message));

function apiResponse(path, predicate = () => true) {
  return page.waitForResponse((response) => {
    const url = new URL(response.url());
    return url.origin === origin && url.pathname === path && predicate(url);
  });
}

async function verifyReplayResponse(response, scored = false) {
  assert.equal(response.status(), 200);
  const data = await response.json();
  assert.equal(data.schema_version, "0");
  assert.equal(data.view, scored ? "scored" : "as_issued");
  const cutoff = Date.parse(data.as_of_utc);
  const identities = new Set();
  for (const row of data.observations) {
    const key = [row.product_id, row.satellite_id, row.band, row.sample_at_utc].join("|");
    assert.ok(!identities.has(key), "duplicate revision in server reply");
    identities.add(key);
    assert.ok(Date.parse(row.bucket_end_utc) <= cutoff && Date.parse(row.available_at_utc) <= cutoff);
  }
  assert.ok(data.forecasts.every((record) => Date.parse(record.issued_at_utc) <= cutoff));
  if (!scored) assert.deepEqual(data.outcomes, []);
  return data;
}

try {
  const latestResponse = apiResponse("/api/v1/forecasts/latest");
  const observationResponse = apiResponse("/api/v1/observations");
  assert.equal((await page.goto(origin + "/live")).status(), 200);
  const [forecastWire, observationWire] = await Promise.all([latestResponse, observationResponse]);
  assert.equal(forecastWire.status(), 200);
  assert.equal(observationWire.status(), 200);
  const latest = await forecastWire.json();
  const observations = await observationWire.json();
  const record = latest.forecast;
  assert.equal(latest.schema_version, "0");
  assert.equal(record.run_id, "live-goes-xrs-v0");
  assert.equal(record.mode, "live");
  if (record.availability === "unavailable") {
    assert.equal(record.probability, null);
    await page.getByText(record.reason === "missing_artifact" ? "Live probability pending validation" : /Forecast unavailable ·/).waitFor();
  }
  assert.ok(observations.items.some((row) => row.availability_basis === "observed"
    && row.product_id === "noaa-swpc-goes-xrs-json" && row.raw_ref.startsWith("sha256:")));
  await page.getByRole("heading", { name: "GOES X-ray flux" }).waitFor();
  assert.equal(await page.getByText("SYNTHETIC FIXTURE", { exact: true }).count(), 0);
  const extraPage = apiResponse("/api/v1/observations", (url) => url.searchParams.has("cursor"));
  await page.getByLabel("Observation window").selectOption("4320");
  assert.equal((await extraPage).status(), 200);
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
    "live view should fit a narrow viewport");
  await page.setViewportSize({ width: 1280, height: 900 });

  const liveReplay = apiResponse("/api/v1/replays/" + record.run_id);
  await page.getByRole("link", { name: "Forecast history and advisories" }).click();
  assert.ok((await verifyReplayResponse(await liveReplay)).forecasts.some((row) => row.forecast_id === record.forecast_id));
  await page.getByText("LIVE NOAA HISTORY", { exact: true }).waitFor();

  const verification = apiResponse("/api/v1/verification/" + record.run_id);
  await page.goto(origin + "/verification?run=" + encodeURIComponent(record.run_id));
  const pending = (await (await verification).json()).verification;
  assert.equal(pending.claim_state, "pending");
  assert.equal(pending.verified_count, null);
  await page.getByText("Verification evidence is pending.").waitFor();
  const unknown = apiResponse("/api/v1/verification/nonexistent-smoke-run");
  await page.getByLabel("Known verification run ID").fill("nonexistent-smoke-run");
  await page.getByRole("button", { name: "Load verification" }).click();
  assert.equal((await unknown).status(), 404);
  await page.getByText(/Verification request failed: Unknown forecast run/).waitFor();
  assert.equal(await page.getByText("Verification evidence is pending.").count(), 0);

  const archiveId = "goes18-2024q2-development-v1";
  const archivePath = "/api/v1/replays/" + archiveId;
  const archive = apiResponse(archivePath);
  await page.goto(origin + "/replay?" + new URLSearchParams({
    run: archiveId, start: "2024-05-09T12:00:00Z", end: "2024-05-10T12:00:00Z",
  }));
  const archiveData = await verifyReplayResponse(await archive);
  assert.ok(archiveData.observations.length > 1000);
  assert.ok(archiveData.observations.every((row) => row.availability_basis === "reconstructed"));
  assert.deepEqual(archiveData.forecasts, []);
  await page.getByRole("heading", { name: "Synchronized historical timeline" }).waitFor();
  await page.getByRole("button", { name: "Older rows" }).click();
  assert.ok(await page.getByRole("table").getByRole("row").count() <= 41);
  const next = apiResponse(archivePath, (url) => Date.parse(url.searchParams.get("as_of")) > Date.parse(archiveData.as_of_utc));
  await page.getByRole("button", { name: "Next step" }).click();
  const nextData = await verifyReplayResponse(await next);
  assert.ok(Date.parse(nextData.as_of_utc) > Date.parse(archiveData.as_of_utc));
  const scored = apiResponse(archivePath, (url) => url.searchParams.get("view") === "scored");
  await page.getByRole("button", { name: "Request scored results" }).click();
  assert.deepEqual((await verifyReplayResponse(await scored, true)).outcomes, []);
  await page.getByText("No outcome is available or visible from the service for this cursor.").waitFor();

  await page.getByRole("heading", { name: "Earth daylight", exact: true }).waitFor();
  const readyGlobe = page.getByRole("button", { name: "Reset view" });
  await readyGlobe.or(page.getByRole("button", { name: "Try again" })).waitFor();
  const globe = await readyGlobe.isVisible() ? "rendered" : "graceful fallback";
  const researchRun = process.env.HELIOGUARD_RESEARCH_RUN;
  if (researchRun) {
    const evidence = apiResponse("/api/v1/verification/" + researchRun);
    await page.goto(origin + "/verification?run=" + encodeURIComponent(researchRun));
    const view = (await (await evidence).json()).verification;
    assert.equal(view.study.scope, "retrospective");
    assert.equal(view.claim_state, "development");
    assert.ok(view.methods.selected.support_count > 0);
    assert.equal(view.methods.selected.support_count, view.verified_count);
    await page.getByRole("img", { name: /Reliability diagram/ }).waitFor();
    const history = apiResponse("/api/v1/replays/" + researchRun);
    await page.getByRole("link", { name: "Explore the historical forecasts" }).click();
    const asIssued = await verifyReplayResponse(await history);
    assert.equal(asIssued.replay_kind, "hindcast");
    assert.ok(asIssued.forecasts.some((f) => f.probability !== null && f.explanation && f.bundle_id));
    await page.getByText("Research model and forecast drivers", { exact: true }).first().click();
    await page.getByText(/Raw log-odds before calibration/).first().waitFor();
    const after = apiResponse("/api/v1/replays/" + researchRun, (url) => url.searchParams.get("view") === "scored");
    await page.getByRole("button", { name: "Request scored results" }).click();
    const researchScored = await verifyReplayResponse(await after, true);
    assert.ok(researchScored.outcomes.length > 0, "Run the API with a 168-hour replay context");
    assert.ok(researchScored.outcomes.every((row) =>
      Date.parse(row.verified_at_utc) <= Date.parse(researchScored.as_of_utc)
      && Date.parse(row.label.mature_at_utc) <= Date.parse(row.verified_at_utc)));
    await page.getByText(/outcome revision/).first().waitFor();
    console.log(JSON.stringify({ researchRun, issued: asIssued.forecasts.length, visibleOutcomes: researchScored.outcomes.length }));
  }
  assert.deepEqual(pageErrors, []);
  console.log(JSON.stringify({
    browser: await browser.version(), origin, liveRowsFirstPage: observations.items.length,
    liveState: record.reason ?? record.availability, archiveRows: archiveData.observations.length,
    verification: "pending and unknown", globe,
  }));
} finally {
  await browser.close();
}
