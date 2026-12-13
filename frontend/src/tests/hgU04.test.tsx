import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import ExplainabilityView from "../features/explainability/ExplainabilityView";
import VerificationView from "../features/verification/VerificationView";
import { fixtureAdapter } from "../api/fixtures";
import type { ApiAdapter } from "../api/adapter";
import type { Verification } from "../api/types/contracts";

describe("HG-U04 explainability", () => {
  it("explains signed fixture contributions and keeps raw scores in a disclosure", async () => {
    render(<ExplainabilityView adapter={fixtureAdapter} />);
    expect(await screen.findByText("Synthetic fixture")).toBeInTheDocument();
    expect(screen.getByText("25%")).toBeInTheDocument();
    expect(screen.getByText("Raised the score").closest("li")).toHaveAttribute("data-direction", "higher");
    const disclosure = screen.getByText("Model details and raw scores");
    expect(disclosure.closest("details")).not.toHaveAttribute("open");
    fireEvent.click(disclosure);
    expect(disclosure.closest("details")).toHaveAttribute("open");
    expect(screen.getByText("+0.25")).toBeVisible();
    expect(screen.getByText(/percentage-point changes/)).toBeVisible();
  });

  it("shows the reference and ranks two negative drivers by magnitude", async () => {
    const fixture = await fixtureAdapter.getLatest();
    const adapter: ApiAdapter = {
      ...fixtureAdapter,
      getLatest: async () => ({
        ...fixture,
        forecast: {
          ...fixture.forecast!,
          probability: 0.12,
          baseline: { method: "xrs_persistence", probability: 0.3 },
          explanation: {
            scale: "log_odds" as const,
            base_value: 0,
            output_value: -3,
            contributions: [
              { feature_group: "recent activity", value: -1 },
              { feature_group: "background", value: -2 },
            ],
          },
        },
      }),
    };
    render(<ExplainabilityView adapter={adapter} />);
    expect(await screen.findByText("12%")).toBeInTheDocument();
    expect(screen.getByText("30%")).toBeInTheDocument();
    expect(screen.getByText(/largest effect and lowered the score/)).toHaveTextContent("Background X-ray flux");
    const [first, second] = screen.getAllByRole("listitem");
    expect(first).toHaveTextContent("Background X-ray flux");
    expect(second).toHaveTextContent("Recent solar activity");
    expect(first).toHaveAttribute("data-direction", "lower");
    expect(second).toHaveAttribute("data-direction", "lower");
  });

  it("handles a valid forecast with no explanation", async () => {
    const adapter: ApiAdapter = {
      ...fixtureAdapter,
      getLatest: vi.fn(async () => ({
        schema_version: "0" as const,
        forecast: {
          ...((await fixtureAdapter.getLatest()).forecast!),
          probability: 0,
          explanation: null,
        },
        empty_reason: null,
      })),
    };
    render(<ExplainabilityView adapter={adapter} />);
    expect(await screen.findByText("0%")).toBeInTheDocument();
    expect(screen.getByText(/Explanation unavailable/)).toBeInTheDocument();
  });

  it("handles missing forecast data", async () => {
    const adapter: ApiAdapter = {
      ...fixtureAdapter,
      getLatest: vi.fn(async () => ({
        schema_version: "0" as const,
        forecast: null,
        empty_reason: "no_forecast" as const,
      })),
    };
    render(<ExplainabilityView adapter={adapter} />);
    expect(await screen.findByText("No forecast is available to explain.")).toBeInTheDocument();
  });
});

describe("HG-U04 verification", () => {
  it("labels reconstructed evidence and renders populated reliability bins with uncertainty", async () => {
    const response = await fixtureAdapter.getVerification("fixture-evidence-run");
    const adapter: ApiAdapter = {
      ...fixtureAdapter,
      getVerification: async () => ({
        ...response,
        verification: {
          ...response.verification,
          study: {
            scope: "retrospective" as const, target: "Synthetic edition test", model: "fixture_logit", calibration: "sigmoid",
            audit_start_utc: "2020-01-01T00:00:00Z", audit_stop_utc: "2020-02-01T00:00:00Z",
            distinct_onsets: 2, quiet_proxy_hours: 72, threshold: .4,
          },
        },
      }),
    };
    render(<VerificationView adapter={adapter} />);
    expect(await screen.findByText("RETROSPECTIVE DEVELOPMENT AUDIT")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Reliability diagram/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Explore the historical forecasts" })).toHaveAttribute(
      "href", expect.stringContaining("run=fixture-evidence-run"),
    );
  });

  it("renders development metrics, support counts and an empty reliability bin", async () => {
    render(<VerificationView adapter={fixtureAdapter} />);
    expect(await screen.findByText("SYNTHETIC FIXTURE")).toBeInTheDocument();
    expect((await screen.findAllByText(/Development evidence/)).length).toBeGreaterThan(0);
    expect(screen.getByText("0.17")).toBeInTheDocument();
    expect(screen.getAllByText("10").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/0\.2083333333/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/0 to 0\.5/)).toBeInTheDocument();
    expect(screen.getByText(/0\.5 to 1/)).toBeInTheDocument();
    expect(screen.getByText(/0 · empty/)).toBeInTheDocument();
  });

  it("handles unavailable verification evidence", async () => {
    const adapter: ApiAdapter = {
      ...fixtureAdapter,
      getVerification: vi.fn(async (): Promise<Verification> => ({
        schema_version: "0",
        verification: {
          run_id: "fixture-evidence-run",
          target_id: "goes_m1_onset_24h",
          split_id: "pending-split",
          claim_state: "pending",
          eligible_count: null,
          issued_count: null,
          verified_count: null,
          positive_count: null,
          reference_method: null,
          reliability_method: null,
          methods: {},
          paired_intervals: null,
          quiet_summary: null,
          reliability_bins: [],
        },
      })),
    };
    render(<VerificationView adapter={adapter} />);
    expect(await screen.findByText("Verification evidence is pending.")).toBeInTheDocument();
    expect(screen.getAllByText("Unavailable").length).toBeGreaterThanOrEqual(4);
  });

  it("requires a known run ID in HTTP mode", async () => {
    const getVerification = vi.fn();
    const adapter: ApiAdapter = {
      mode: "http",
      getCase: vi.fn(),
      getCaseBriefing: vi.fn(),
      getVerification,
      getLatest: vi.fn(),
      getLiveHistory: vi.fn(),
      getWarningPreview: vi.fn().mockResolvedValue({ report: null }),
      getObservations: vi.fn(),
      getReplay: vi.fn(),
      scoreUploadedForecast: vi.fn(),
      getFoundationStatus: vi.fn(),
      getInfo: vi.fn(),
    };
    render(<VerificationView adapter={adapter} />);
    expect(screen.getByText(/Enter a known run ID/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Known verification run ID"), { target: { value: "known-run" } });
    fireEvent.click(screen.getByRole("button", { name: "Load verification" }));
  });
});
