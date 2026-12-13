// Run against the local source server or an extracted Windows build.
import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const origin = new URL(process.env.HELIOGUARD_SMOKE_URL ?? "http://127.0.0.1:8000").origin;
const browser = await chromium.launch({
  ...(process.env.HELIOGUARD_BROWSER_PATH ? { executablePath: process.env.HELIOGUARD_BROWSER_PATH } : { channel: "msedge" }),
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});
const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
const errors = [];
const scored = [];
page.on("pageerror", e => errors.push(e.message));
page.setDefaultTimeout(30000);
await page.route("**/*", route => {
  const url = new URL(route.request().url());
  if (url.protocol.startsWith("http") && url.origin !== origin) {
    errors.push(url.href);
    return route.abort();
  }
  if (url.pathname.startsWith("/api/v1/cases/") && url.searchParams.get("view") === "scored") scored.push(url);
  return route.continue();
});

async function checkCase(prediction, baseline, flare, onset, review, expectedCount) {
  const reveal = page.getByRole("button", { name: "Reveal verified outcome" });
  const forecast = page.locator(".case-prob");
  await forecast.getByText(prediction, { exact: true }).waitFor();
  await forecast.getByText(baseline, { exact: true }).waitFor();
  assert.equal(await page.locator(".case-drivers b").count(), 2);
  await page.getByRole("button", { name: "Reset view" }).waitFor();
  assert.equal(await reveal.isDisabled(), true);
  assert.equal(await page.locator(".case-outcome").count(), 0);
  await page.getByText("Preview risk thresholds", { exact: true }).click();
  const commonCut = page.getByRole("spinbutton", { name: "Moderate" });
  await commonCut.fill("90");
  await page.getByText("Enter ordered thresholds greater than 0, with Critical at or below 100.").waitFor();
  await page.getByRole("button", { name: "Reset preview thresholds" }).click();
  await page.getByText("Preview category at " + prediction).waitFor();
  await page.getByText("Ask about this forecast", { exact: true }).click();
  await page.getByLabel("Question", { exact: true }).selectOption("outcome");
  await page.getByText(/Outcome withheld/).waitFor();
  const issuedAt = await page.locator(".earth-daylight time").getAttribute("datetime");
  const pinned = await forecast.textContent();
  await page.getByRole("button", { name: /Advance 24 hours/ }).press("Enter");
  assert.equal(Date.parse(await page.locator(".earth-daylight time").getAttribute("datetime")), Date.parse(issuedAt) + 86400000);
  assert.equal(await reveal.isDisabled(), true);
  await page.getByRole("button", { name: /Advance to verification/ }).click();
  assert.equal(scored.length, expectedCount - 1);
  assert.ok(!(await page.locator("body").innerText()).includes(flare));
  await reveal.press("Enter");
  await page.locator(".case-outcome").getByText(new RegExp(flare)).waitFor();
  await page.getByText("Daylight at observed onset", { exact: true }).waitFor();
  await page.locator(".briefing-answer").getByText(new RegExp(flare)).waitFor();
  assert.equal(scored.length, expectedCount);
  assert.equal(scored.at(-1).searchParams.get("as_of"), review);
  assert.equal(await forecast.textContent(), pinned);
  assert.equal(Date.parse(await page.locator(".earth-daylight time").getAttribute("datetime")), Date.parse(onset));
  await page.getByRole("button", { name: "Reset", exact: true }).click();
  assert.equal(await page.locator(".case-outcome").count(), 0);
  await page.getByText(/Outcome withheld/).waitFor();
  assert.equal(await page.locator(".briefing-answer").getByText(new RegExp(flare)).count(), 0);
  assert.equal(await page.locator(".earth-daylight time").getAttribute("datetime"), issuedAt);
  assert.equal(await reveal.isDisabled(), true);
}

try {
  await page.goto(origin);
  await page.getByRole("link", { name: "Explore a real forecast" }).click();
  await checkCase("79.2%", "69.8%", "M3.9", "2025-08-07T10:40:00Z", "2025-08-12T00:00:00Z", 1);
  await page.getByRole("link", { name: "02 Aug 2025" }).click();
  await checkCase("29.0%", "33.5%", "M2.9", "2025-08-03T13:50:00Z", "2025-08-07T00:00:00Z", 2);
  await page.goBack();
  await page.locator(".case-prob").getByText("79.2%", { exact: true }).waitFor();
  assert.equal(await page.locator(".case-outcome").count(), 0);
  await page.goForward();
  await page.locator(".case-prob").getByText("29.0%", { exact: true }).waitFor();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 390, height: 844 });
  for (const selector of [".case-card", ".case-earth", ".case-prob", ".case-actions", ".case-tools", ".app-view-nav"]) {
    const bounds = await page.locator(selector).boundingBox();
    assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= 391, selector);
  }
  await page.getByRole("link", { name: /See study results/ }).click();
  await page.getByRole("img", { name: /Reliability diagram/ }).waitFor();
  await page.locator(".study-reliability [tabindex]").first().focus();
  await page.getByText(/observed across/).waitFor();
  await page.getByText("Study details, run selection and statistical tables").click();
  await page.getByRole("columnheader", { name: "False-positive rate", exact: true }).waitFor();
  await page.getByRole("columnheader", { name: "UTC weeks", exact: true }).waitFor();
  assert.match(await page.locator(".score-pair").innerText(), /0.181[\s\S]+0.211[\s\S]+14%[\s\S]+3,383/);
  assert.match(await page.locator(".quiet-limit").innerText(), /0 of 4/);
  for (const selector of [".study-evidence", ".score-pair", ".quiet-limit", ".study-reliability svg"]) {
    const bounds = await page.locator(selector).boundingBox();
    assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= 391, selector);
  }
  await page.goto(origin + "/support");
  await page.getByRole("link", { name: "SWPC event reports" }).waitFor();
  await page.addInitScript(() => {
    const get = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(kind, ...args) {
      return kind.includes("webgl") ? null : get.call(this, kind, ...args);
    };
  });
  await page.goto(origin + "/replay");
  const map = page.getByRole("img", { name: /Daylight map/ });
  await map.waitFor();
  const before = await map.locator("polygon").getAttribute("points");
  await page.getByRole("button", { name: "Verification", exact: true }).click();
  await page.getByRole("button", { name: "Reveal verified outcome" }).click();
  await page.getByText("Daylight at observed onset").waitFor();
  await map.waitFor();
  assert.notEqual(before, await map.locator("polygon").getAttribute("points"));
  assert.deepEqual(errors, []);
  console.log("Passed both cases, time gates, rewind, study, narrow screen, offline requests, Cesium and 2D fallback.");
} finally {
  await browser.close();
}
