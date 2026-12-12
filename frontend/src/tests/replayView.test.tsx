import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createHttpAdapter } from "../api/http";
import { fixtureAdapter, getReplayFixtureRange } from "../api/fixtures";
import type { ApiAdapter } from "../api/adapter";
import type { Replay } from "../api/types/contracts";
import ReplayView from "../features/replay/ReplayView";

const fixtureRange = getReplayFixtureRange();
const startMs = Date.parse(fixtureRange.start);
const endMs = Date.parse(fixtureRange.end);

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("ReplayView", () => {
  it("opens as-issued at a UTC cursor and uses one cursor for the timeline", async () => {
    const getReplay = vi.fn(fixtureAdapter.getReplay);
    const adapter: ApiAdapter = { ...fixtureAdapter, getReplay };
    render(<ReplayView adapter={adapter} />);

    expect(await screen.findByText(/Event probability: 25%/)).toBeInTheDocument();
    expect(screen.getByText("AS-ISSUED · OUTCOMES HIDDEN")).toBeInTheDocument();
    expect(screen.getByText("HISTORICAL UTC CURSOR")).toBeInTheDocument();
    expect(screen.getByText(/Simulated playback advances 1 historical hour per second/)).toBeInTheDocument();
    expect(screen.getByText("Model version: fixture-bundle-01")).toBeInTheDocument();
    expect(screen.getByText("ARCHIVE DATA")).toBeInTheDocument();
    expect(screen.getByText("SYNTHETIC FIXTURE")).toBeInTheDocument();
    expect(screen.getByText("Outcomes are hidden in as-issued mode. Request scored results explicitly for this cursor to see server-permitted outcomes.")).toBeInTheDocument();
    expect(screen.queryByText(/Label y:/)).not.toBeInTheDocument();
    expect(getReplay).toHaveBeenCalledWith(fixtureRange.runId, new Date(startMs).toISOString(), "as_issued");

    const slider = screen.getByRole("slider", { name: /Select historical cursor timestamp/ });
    expect(slider).toHaveAttribute("aria-valuetext", "01 Jan 2020 12:00:20 UTC");
    const cursorLine = document.querySelector(".replay-cursor-line");
    expect(cursorLine).toBeInTheDocument();
    const initialX = cursorLine?.getAttribute("x1");

    fireEvent.change(slider, { target: { value: String(startMs + 60 * 60 * 1000) } });
    expect(await screen.findAllByText(/01 Jan 2020 13:00:00 UTC/)).not.toHaveLength(0);
    expect(slider).toHaveAttribute("aria-valuetext", "01 Jan 2020 13:00:20 UTC");
    expect(getReplay).toHaveBeenLastCalledWith(
      fixtureRange.runId,
      new Date(startMs + 60 * 60 * 1000).toISOString(),
      "as_issued",
    );
    expect(document.querySelector(".replay-cursor-line")?.getAttribute("x1")).not.toBe(initialX);
  }, 10000);

  it("steps, plays and pauses using the same UTC cursor", async () => {
    vi.useFakeTimers();
    render(<ReplayView adapter={fixtureAdapter} />);
    const slider = screen.getByRole("slider", { name: /Select historical cursor timestamp/ });
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    fireEvent.click(screen.getByRole("button", { name: "Next step" }));
    expect(slider).toHaveValue(String(startMs + 60 * 60 * 1000));
    fireEvent.click(screen.getByRole("button", { name: "Previous step" }));
    expect(slider).toHaveValue(String(startMs));

    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(slider).toHaveValue(String(startMs + 60 * 60 * 1000));

    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    const pausedAt = slider.getAttribute("value") ?? (slider as HTMLInputElement).value;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect((slider as HTMLInputElement).value).toBe(pausedAt);
  });

  it("requires scored requests and only reveals mature outcomes at their eligible cursor", async () => {
    const getReplay = vi.fn(fixtureAdapter.getReplay);
    const adapter: ApiAdapter = { ...fixtureAdapter, getReplay };
    render(<ReplayView adapter={adapter} />);

    await screen.findByText(/Event probability: 25%/);
    fireEvent.click(screen.getByRole("button", { name: "Request scored results" }));
    expect(await screen.findByText("No outcome is available or visible from the service for this cursor.")).toBeInTheDocument();
    expect(getReplay).toHaveBeenLastCalledWith(fixtureRange.runId, new Date(startMs).toISOString(), "scored");
    expect(screen.queryByText(/Label y:/)).not.toBeInTheDocument();

    const slider = screen.getByRole("slider", { name: /Select historical cursor timestamp/ });
    fireEvent.change(slider, { target: { value: String(endMs) } });
    expect(await screen.findByText("AS-ISSUED · OUTCOMES HIDDEN")).toBeInTheDocument();
    expect(screen.queryByText(/Label y:/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Request scored results" }));
    expect(await screen.findByText(/verified · 02 Jan 2020 12:35:00 UTC/i)).toBeInTheDocument();
    expect(screen.getByText("Label y: 1")).toBeInTheDocument();
    expect(getReplay).toHaveBeenLastCalledWith(fixtureRange.runId, new Date(endMs).toISOString(), "scored");
    const callsBeforeRefresh = getReplay.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Refresh scored results" }));
    await waitFor(() => expect(getReplay).toHaveBeenCalledTimes(callsBeforeRefresh + 1));

    fireEvent.change(slider, { target: { value: String(startMs) } });
    expect(await screen.findByText("AS-ISSUED · OUTCOMES HIDDEN")).toBeInTheDocument();
    expect(screen.queryByText(/Label y:/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Request scored results" }));
    expect(await screen.findByText("No outcome is available or visible from the service for this cursor.")).toBeInTheDocument();
    expect(getReplay).toHaveBeenLastCalledWith(fixtureRange.runId, new Date(startMs).toISOString(), "scored");
  });

  it("rejects a future scored outcome returned for an earlier cursor", async () => {
    const matured = await fixtureAdapter.getReplay(fixtureRange.runId, fixtureRange.end, "scored");
    const adapter: ApiAdapter = {
      ...fixtureAdapter,
      getReplay: async (_runId: string, asOf: string, view: Replay["view"]): Promise<Replay> => ({
        ...matured,
        as_of_utc: asOf,
        view,
      }),
    };
    render(<ReplayView adapter={adapter} />);

    await screen.findByText(/Event probability: 25%/);
    fireEvent.click(screen.getByRole("button", { name: "Request scored results" }));

    expect(await screen.findByText("No outcome is available or visible from the service for this cursor.")).toBeInTheDocument();
    expect(screen.queryByText(/Label y:/)).not.toBeInTheDocument();
    expect(screen.queryByText(/verified · 02 Jan 2020/)).not.toBeInTheDocument();
  });

  it.each([
    ["archive", "ARCHIVE DATA"],
    ["hindcast", "HINDCAST DATA"],
    ["illustration", "ILLUSTRATIVE DATA"],
  ] as const)("labels %s provenance from the replay response", async (kind, label) => {
    const getReplay = async (runId: string, asOf: string, view: Replay["view"]) => ({
      ...await fixtureAdapter.getReplay(runId, asOf, view),
      replay_kind: kind,
    });
    const adapter: ApiAdapter = { ...fixtureAdapter, getReplay };
    render(<ReplayView adapter={adapter} />);

    expect(await screen.findByText(label)).toBeInTheDocument();
    expect(screen.getByText("SYNTHETIC FIXTURE")).toBeInTheDocument();
  });

  it("represents missing replay, observation and forecast data without filling gaps", async () => {
    const getReplay = async (runId: string, asOf: string, view: Replay["view"]) => ({
      ...await fixtureAdapter.getReplay(runId, asOf, view),
      observations: [],
      forecasts: [],
      advisories: [],
      outcomes: [],
    });
    const adapter: ApiAdapter = { ...fixtureAdapter, getReplay };
    render(<ReplayView adapter={adapter} />);

    expect(await screen.findByText("No replay data is available at this cursor.")).toBeInTheDocument();
    expect(screen.getByText("No eligible observation samples at this cursor.")).toBeInTheDocument();
    expect(screen.getByText("No forecast issues are available at this cursor.")).toBeInTheDocument();
  });

  it("keeps null observation and forecast values unavailable rather than filling them", async () => {
    const getReplay = async (runId: string, asOf: string, view: Replay["view"]) => {
      const replay = await fixtureAdapter.getReplay(runId, asOf, view);
      return {
        ...replay,
        observations: replay.observations.map((observation) => ({ ...observation, flux_w_m2: null })),
        forecasts: replay.forecasts.map((forecast) => ({
          ...forecast,
          probability: null,
          baseline: null,
        })),
      };
    };
    const adapter: ApiAdapter = { ...fixtureAdapter, getReplay };
    render(<ReplayView adapter={adapter} />);

    expect(await screen.findByText(/Event probability: Not provided/)).toBeInTheDocument();
    expect(screen.getAllByText("Not provided").length).toBeGreaterThan(0);
    expect(document.querySelectorAll(".replay-chart circle:not(.replay-cursor-cap)")).toHaveLength(0);
  });

  it("cancels superseded HTTP requests and ignores delayed responses for older cursors", async () => {
    const adapter = createHttpAdapter("http://api.test");
    const requests: Array<{
      asOf: string;
      view: Replay["view"];
      signal: AbortSignal;
      resolve: (response: Replay) => void;
    }> = [];
    vi.spyOn(adapter, "getReplay").mockImplementation((_runId, asOf, view, signal) =>
      new Promise<Replay>((resolve) => requests.push({ asOf, view, signal, resolve })),
    );
    render(<ReplayView adapter={adapter} />);

    fireEvent.change(screen.getByLabelText("Replay run ID"), { target: { value: fixtureRange.runId } });
    fireEvent.change(screen.getByLabelText("Window start (UTC ISO 8601)"), { target: { value: fixtureRange.start } });
    fireEvent.change(screen.getByLabelText("Window end (UTC ISO 8601)"), { target: { value: fixtureRange.end } });
    fireEvent.click(screen.getByRole("button", { name: "Load replay window" }));
    await waitFor(() => expect(requests).toHaveLength(1));

    const slider = screen.getByRole("slider", { name: /Select historical cursor timestamp/ });
    fireEvent.change(slider, { target: { value: String(endMs) } });
    await waitFor(() => expect(requests).toHaveLength(2));
    expect(requests[0].signal.aborted).toBe(true);

    const latestResponse = await fixtureAdapter.getReplay(fixtureRange.runId, fixtureRange.end, "as_issued");
    await act(async () => requests[1].resolve(latestResponse));
    expect(await screen.findAllByText(/01 Jan 2020 13:00:00 UTC/)).not.toHaveLength(0);

    const oldResponse = await fixtureAdapter.getReplay(fixtureRange.runId, fixtureRange.start, "as_issued");
    await act(async () => requests[0].resolve(oldResponse));
    expect(slider).toHaveValue(String(endMs));
    expect(screen.getAllByText(/01 Jan 2020 13:00:00 UTC/)).not.toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Request scored results" }));
    await waitFor(() => expect(requests).toHaveLength(3));
    fireEvent.change(slider, { target: { value: String(startMs) } });
    await waitFor(() => expect(requests).toHaveLength(4));
    expect(requests[2].view).toBe("scored");
    expect(requests[2].signal.aborted).toBe(true);
    expect(screen.queryByText(/Label y:/)).not.toBeInTheDocument();

    const earlierAsIssued = await fixtureAdapter.getReplay(fixtureRange.runId, fixtureRange.start, "as_issued");
    await act(async () => requests[3].resolve(earlierAsIssued));
    const delayedMatured = await fixtureAdapter.getReplay(fixtureRange.runId, fixtureRange.end, "scored");
    await act(async () => requests[2].resolve(delayedMatured));
    expect(slider).toHaveValue(String(startMs));
    expect(screen.queryByText(/Label y:/)).not.toBeInTheDocument();
  });

  it("requires explicit UTC ISO timestamps for HTTP replay windows", async () => {
    render(<ReplayView adapter={createHttpAdapter("http://api.test")} />);
    fireEvent.change(screen.getByLabelText("Replay run ID"), { target: { value: "known-run" } });
    fireEvent.change(screen.getByLabelText("Window start (UTC ISO 8601)"), { target: { value: "2020-01-01 12:00" } });
    fireEvent.change(screen.getByLabelText("Window end (UTC ISO 8601)"), { target: { value: "2020-01-02T12:00:00Z" } });
    fireEvent.click(screen.getByRole("button", { name: "Load replay window" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter both timestamps as UTC ISO 8601 values ending in Z.");
  });

  it("surfaces an unimplemented HTTP replay route instead of inventing data", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 404 })));
    render(<ReplayView adapter={createHttpAdapter("http://api.test")} />);

    fireEvent.change(screen.getByLabelText("Replay run ID"), { target: { value: "known-run" } });
    fireEvent.change(screen.getByLabelText("Window start (UTC ISO 8601)"), { target: { value: fixtureRange.start } });
    fireEvent.change(screen.getByLabelText("Window end (UTC ISO 8601)"), { target: { value: fixtureRange.end } });
    fireEvent.click(screen.getByRole("button", { name: "Load replay window" }));

    expect(await screen.findByText(/Replay request failed: .*pending implementation in the FastAPI service/)).toBeInTheDocument();
  });
});
