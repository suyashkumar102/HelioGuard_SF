import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { fixtureAdapter } from "../api/fixtures";
import type { ApiAdapter } from "../api/adapter";
import { getFixture } from "../api/fixtures";
import { latestForecastSchema, type LatestForecast, type Observation } from "../api/types/contracts";
import LiveView, { formatUtc, observationAge } from "../features/live/LiveView";
import { selectObservationRevisions, sourceSwitches, splitAtMissingIntervals, validBandPoints } from "../features/live/chart";

const fixedNow = () => new Date("2020-01-01T12:00:00Z");

function adapterFor(key: "latest_available" | "latest_valid_zero" | "latest_unavailable" | "latest_no_forecast"): ApiAdapter {
  const response = latestForecastSchema.parse(getFixture(key));
  return {
    ...fixtureAdapter,
    getLatest: async () => response,
  };
}

describe("LiveView", () => {
  it("renders a valid 0% probability and marks fixture data as synthetic", async () => {
    render(<LiveView adapter={adapterFor("latest_valid_zero")} now={fixedNow} />);
    expect(await screen.findByText("0%", { selector: ".live-probability" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Forecast 0% on a 0 to 100% scale/ })).toBeInTheDocument();
    expect(screen.getByText("SYNTHETIC FIXTURE")).toBeInTheDocument();
    expect(screen.getByText("EVENT PROBABILITY")).toBeInTheDocument();
    expect(screen.getAllByText(/01 Jan 2020 12:00:00 UTC/).length).toBeGreaterThan(0);
  });

  it("distinguishes unavailable forecasts and no forecast issues", async () => {
    const unavailable = render(<LiveView adapter={adapterFor("latest_unavailable")} now={fixedNow} />);
    expect(await screen.findByText(/Forecast unavailable/)).toBeInTheDocument();
    expect(screen.getByText("Observation quality reports stale or unavailable data.")).toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: /0 to 100% scale/ })).toBeNull();
    unavailable.unmount();

    render(<LiveView adapter={adapterFor("latest_no_forecast")} now={fixedNow} />);
    expect(await screen.findByText("No forecast issue has been recorded.")).toBeInTheDocument();
    expect(screen.getByText("No forecast provenance is available.")).toBeInTheDocument();
  });

  it("labels expired fixture forecasts historical rather than current", async () => {
    render(<LiveView adapter={adapterFor("latest_available")} now={() => new Date("2021-01-01T12:00:00Z")} />);
    expect(await screen.findByText("HISTORICAL FORECAST · not current")).toBeInTheDocument();
    expect(screen.getByText("25%", { selector: ".live-probability" })).toBeInTheDocument();
    expect(screen.getByText("02 Jan 2020 12:00:00 UTC")).toBeInTheDocument();
    expect(screen.getByText("Raw model score")).toBeInTheDocument();
  });

  it("reports degraded forecast quality and incomplete XRS band data", async () => {
    const response: LatestForecast = latestForecastSchema.parse(getFixture("latest_available"));
    const degradedAdapter: ApiAdapter = {
      ...fixtureAdapter,
      getLatest: async (): Promise<LatestForecast> => ({
        ...response,
        forecast: {
          ...response.forecast!,
          availability: "degraded" as const,
          quality: { ...response.forecast!.quality!, state: "degraded" as const },
        },
      }),
      getObservations: async () => {
        const observations = await fixtureAdapter.getObservations();
        return { ...observations, items: observations.items.filter((item) => item.band === "xrs_a") };
      },
    };
    render(<LiveView adapter={degradedAdapter} now={fixedNow} />);
    expect(await screen.findByText("Degraded data quality")).toBeInTheDocument();
    expect(screen.getByText("XRS-B · 1–8 Å: no valid samples")).toBeInTheDocument();
  });

  it("keeps a short-band receipt distinct from the provider and browser clocks", async () => {
    const observations = await fixtureAdapter.getObservations();
    const sample = observations.items.find((row) => row.band === "xrs_a")!;
    const adapter: ApiAdapter = {
      ...adapterFor("latest_no_forecast"),
      getObservations: async () => ({ ...observations, items: [{
        ...sample, availability_basis: "observed" as const, first_seen_at_utc: "2020-01-01T11:59:45Z",
        published_at_utc: "2020-01-01T11:59:30Z",
      }] }),
    };
    render(<LiveView adapter={adapter} now={fixedNow} />);
    const received = await screen.findByText("XRS-A local receipt (UTC)");
    expect(received.nextElementSibling).toHaveTextContent("11:59:45 UTC");
    expect(screen.getByText("Provider publication (UTC)").nextElementSibling).toHaveTextContent("11:59:30 UTC");
    expect(screen.getByText("Latest usable XRS-B sample (UTC)").nextElementSibling).toHaveTextContent("Not provided");
    await waitFor(() => {
      expect(screen.getByText("Browser last fetched observations (UTC)").nextElementSibling).toHaveTextContent("12:00:00 UTC");
    });
  });

  it("retains a successful forecast and visibly marks it stale after refresh fails", async () => {
    let calls = 0;
    const response: LatestForecast = latestForecastSchema.parse(getFixture("latest_available"));
    const adapter: ApiAdapter = {
      ...fixtureAdapter,
      getLatest: async () => {
        calls += 1;
        if (calls > 1) throw new Error("service unavailable");
        return response;
      },
    };
    render(<LiveView adapter={adapter} now={fixedNow} />);
    expect(await screen.findByText("25%", { selector: ".live-probability" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText(/retaining last successful forecast/)).toBeInTheDocument();
    expect(screen.getByText("25%", { selector: ".live-probability" })).toBeInTheDocument();
  });

  it("reports loading and failure without inventing an empty forecast", async () => {
    let rejectLatest!: (error: Error) => void;
    const adapter: ApiAdapter = {
      ...fixtureAdapter,
      getLatest: () => new Promise<LatestForecast>((_, reject) => { rejectLatest = reject; }),
    };
    render(<LiveView adapter={adapter} now={fixedNow} />);
    expect(screen.getByText("Loading latest forecast…")).toBeInTheDocument();
    await act(async () => rejectLatest(new Error("network unavailable")));
    await waitFor(() => expect(screen.getByText(/Forecast request failed: network unavailable/)).toBeInTheDocument());
    expect(screen.getByText("Awaiting a validated forecast response.")).toBeInTheDocument();
  });
});

describe("LiveView UTC and GOES chart helpers", () => {
  it("formats UTC timestamps and calculates observation age", () => {
    expect(formatUtc("2020-01-01T12:00:00Z")).toContain("01 Jan 2020 12:00:00 UTC");
    expect(observationAge("2020-01-01T11:58:00Z", fixedNow())).toBe("2 min");
    expect(observationAge(null, fixedNow())).toBe("Not provided");
  });

  it("leaves missing XRS intervals as separate line segments", async () => {
    const { items } = await fixtureAdapter.getObservations();
    const base = items.find((item) => item.band === "xrs_a")!;
    const observations: Observation[] = [
      { ...base, sample_at_utc: "2020-01-01T11:00:00Z", bucket_end_utc: "2020-01-01T11:01:00Z", flux_w_m2: 1e-8 },
      { ...base, sample_at_utc: "2020-01-01T11:01:00Z", bucket_end_utc: "2020-01-01T11:02:00Z", flux_w_m2: 2e-8 },
      { ...base, sample_at_utc: "2020-01-01T11:03:00Z", bucket_end_utc: "2020-01-01T11:04:00Z", flux_w_m2: 3e-8 },
      { ...base, sample_at_utc: "2020-01-01T11:04:00Z", bucket_end_utc: "2020-01-01T11:05:00Z", flux_w_m2: null },
    ];
    const points = validBandPoints(observations, "xrs_a");
    expect(splitAtMissingIntervals(points)).toHaveLength(2);
    expect(points).toHaveLength(3);
  });

  it("marks data-source changes", async () => {
    const { items } = await fixtureAdapter.getObservations();
    const base = items[0];
    const observations: Observation[] = [
      base,
      { ...base, sample_at_utc: "2020-01-01T11:59:00Z", bucket_end_utc: "2020-01-01T12:00:00Z",
        product_id: "alternate-product" },
    ];
    expect(sourceSwitches(observations)).toEqual([Date.parse("2020-01-01T11:59:00Z")]);
  });

  it("uses one visible revision and never restores an older clean value over a flagged correction", async () => {
    const { items } = await fixtureAdapter.getObservations();
    const initial = items.find((item) => item.band === "xrs_b")!;
    const corrected = { ...initial, revision: 1, quality_flags: ["electron_contamination"],
                        flux_w_m2: 1e-4, available_at_utc: "2020-01-01T12:30:00Z", raw_ref: "correction" };
    const separate = { ...initial, satellite_id: "second-satellite", raw_ref: "different-source" };
    const all = [corrected, initial, separate, initial];
    expect(selectObservationRevisions(all, Date.parse("2020-01-01T12:00:00Z"))).toEqual([initial, separate]);
    expect(validBandPoints(all, "xrs_b").map((point) => point.observation)).toEqual([separate]);
    expect(validBandPoints([initial, initial], "xrs_b")).toHaveLength(1);
  });
});
