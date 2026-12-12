import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import ExplainabilityView from "../features/explainability/ExplainabilityView";
import VerificationView from "../features/verification/VerificationView";
import { WarningPreview } from "../features/verification/WarningPreview";
import { createHttpAdapter } from "../api/http";
import { fixtureAdapter } from "../api/fixtures";
import type { ApiAdapter } from "../api/adapter";
import type { Verification, WarningPreviewResponse } from "../api/types/contracts";

describe("HG-U04 explainability", () => {
  it("renders signed fixture contributions and conservative scale text", async () => {
    render(<ExplainabilityView adapter={fixtureAdapter} />);
    expect(await screen.findByText("SYNTHETIC FIXTURE")).toBeInTheDocument();
    expect(screen.getByText("25%")).toBeInTheDocument();
    expect(screen.getAllByText("+0.25").length).toBeGreaterThan(0);
    expect(screen.getByText("Positive factors (1)")).toBeInTheDocument();
    expect(screen.getByText("Negative factors (0)")).toBeInTheDocument();
    expect(screen.getByText("Raw model base value")).toBeInTheDocument();
    expect(screen.getByText("Server raw model output")).toBeInTheDocument();
    expect(screen.getByText("Base value plus signed contributions reconciles with the server-provided raw model output.")).toBeInTheDocument();
    expect(screen.getByText(/not automatically percentage-point changes/i)).toBeInTheDocument();
  });

  it("withholds itemized contributions when they do not reconcile with the raw output", async () => {
    const response = await fixtureAdapter.getLatest();
    const adapter: ApiAdapter = {
      ...fixtureAdapter,
      getLatest: async () => ({
        ...response,
        forecast: {
          ...response.forecast!,
          explanation: { ...response.forecast!.explanation!, output_value: -0.5 },
        },
      }),
    };
    render(<ExplainabilityView adapter={adapter} />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Contributions do not reconcile with the server-provided raw model output",
    );
    expect(screen.queryByText("Positive factors (1)")).not.toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Readable feature-contribution details" })).not.toBeInTheDocument();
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
    expect(screen.getAllByText(/1 of 2 reachable first onsets detected/)).not.toHaveLength(0);
    expect(screen.getAllByText(/Unreachable and censored first-onset totals are not provided/)).not.toHaveLength(0);
    expect(screen.getByText(/not uncertainty intervals for an individual forecast/)).toBeInTheDocument();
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
      getFoundationStatus: vi.fn(),
      getInfo: vi.fn(),
    };
    render(<VerificationView adapter={adapter} />);
    expect(screen.getByText(/Enter a known run ID/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Known verification run ID"), { target: { value: "known-run" } });
    fireEvent.click(screen.getByRole("button", { name: "Load verification" }));
  });

  it("labels warning policy comparisons as read-only and shows their burden metrics", async () => {
    const report: WarningPreviewResponse = {
      report: {
        scope: "research_preview",
        policy_count: 1,
        scenarios: {
          "0.35/2/0/0": {
            "fold-a": {
              hits: 1, events: 2, misses: 1, episode_precision: 0.5,
              false_episodes: 1, warning_hours: 4, lead_minutes: 60, unresolved: 0,
            },
          },
        },
        december_expiry: {
          onset_utc: "2020-12-27T00:00:00Z",
          renewal: { true: [], false: [] },
        },
      },
    };
    const adapter = {
      ...createHttpAdapter(),
      getWarningPreview: async () => report,
    };
    render(<WarningPreview adapter={adapter} />);

    fireEvent.click(await screen.findByText("Warning policy research preview · read-only"));
    expect(screen.getByText(/This preview does not execute policies; no notification policy is active/)).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Recall (hits / events)" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "False episodes" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /activate|enable|issue/i })).not.toBeInTheDocument();
  });
});
