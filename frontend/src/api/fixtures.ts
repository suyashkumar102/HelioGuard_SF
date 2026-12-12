import fixtureData from "../../../docs/team/fixtures/api_v0.json";
import {
  latestForecastSchema,
  observationsSchema,
  replaySchema,
  verificationResponseSchema,
  type LatestForecast,
  type Observations,
  type Replay,
  type Verification,
} from "./types/contracts";
import { parseContract } from "./parser";
import { filterReplayAtCursor } from "./replay";

const replayRangeSchema = replaySchema.pick({ run_id: true, as_of_utc: true });

export type FixtureKey =
  | "latest_no_forecast"
  | "latest_available"
  | "latest_valid_zero"
  | "latest_unavailable"
  | "replay_as_issued"
  | "replay_scored_before_maturity"
  | "replay_scored_after_maturity"
  | "verification_response";

export interface ReplayFixtureRange {
  runId: string;
  start: string;
  end: string;
}

export function getFixture(key: FixtureKey): unknown {
  if (!("fixture_only" in fixtureData) || fixtureData.fixture_only !== true) {
    throw new Error("Fixture pack is missing its synthetic-fixture marker");
  }
  return (fixtureData as Record<string, unknown>)[key];
}

export function getReplayFixtureRange(): ReplayFixtureRange {
  const start = parseContract(replayRangeSchema, getFixture("replay_as_issued"), "Replay start fixture");
  const end = parseContract(replayRangeSchema, getFixture("replay_scored_after_maturity"), "Replay end fixture");
  return { runId: start.run_id, start: start.as_of_utc, end: end.as_of_utc };
}

function getReplayWithoutOutcomes(key: FixtureKey, label: string): Replay {
  const fixture = getFixture(key);
  if (typeof fixture !== "object" || fixture === null || Array.isArray(fixture)) {
    throw new Error(`${label} must be a replay object`);
  }
  return parseContract(
    replaySchema,
    { ...(fixture as Record<string, unknown>), outcomes: [] },
    label,
  );
}

export interface FixtureAdapter {
  mode: "fixture";
  getLatest(): Promise<LatestForecast>;
  getObservations(): Promise<Observations>;
  getReplay(runId: string, asOf: string, view: "as_issued" | "scored"): Promise<Replay>;
  getVerification(runId: string): Promise<Verification>;
  getFoundationStatus(): Promise<Record<string, unknown>>;
}

export const fixtureAdapter: FixtureAdapter = {
  mode: "fixture",
  async getLatest() {
    return parseContract(latestForecastSchema, getFixture("latest_available"), "Latest forecast fixture");
  },
  async getObservations() {
    const replay = parseContract(replaySchema, getFixture("replay_as_issued"), "Replay observation fixture");
    return parseContract(
      observationsSchema,
      { schema_version: "0", items: replay.observations, next_cursor: null },
      "Observations fixture",
    );
  },
  async getReplay(runId, asOf, view) {
    const initial = parseContract(replaySchema, getFixture("replay_as_issued"), "Replay fixture");
    const cursorMs = Date.parse(asOf);
    const bounds = getReplayFixtureRange();
    if (runId !== bounds.runId) throw new Error(`Unknown synthetic replay run: ${runId}`);
    if (!Number.isFinite(cursorMs) || cursorMs < Date.parse(bounds.start) || cursorMs > Date.parse(bounds.end)) {
      throw new Error("The requested cursor is outside the documented synthetic replay fixture range");
    }

    const laterAsIssued = getReplayWithoutOutcomes(
      "replay_scored_after_maturity",
      "As-issued replay fixture",
    );
    const scored = view === "scored"
      ? cursorMs === Date.parse(bounds.end)
        ? parseContract(replaySchema, getFixture("replay_scored_after_maturity"), "Matured replay fixture")
        : parseContract(replaySchema, getFixture("replay_scored_before_maturity"), "Pre-maturity replay fixture")
      : null;
    const forecasts = new Map(
      [...initial.forecasts, ...laterAsIssued.forecasts].map((forecast) => [forecast.forecast_id, forecast]),
    );
    const advisories = new Map(
      [...initial.advisories, ...laterAsIssued.advisories].map((advisory) => [advisory.advisory_id, advisory]),
    );
    const source = scored ?? (cursorMs === Date.parse(bounds.start) ? initial : laterAsIssued);
    const response = {
      ...source,
      as_of_utc: new Date(cursorMs).toISOString(),
      view,
      observations: [...initial.observations, ...laterAsIssued.observations],
      forecasts: [...forecasts.values()],
      advisories: [...advisories.values()],
      outcomes: scored?.outcomes ?? [],
    };
    return parseContract(
      replaySchema,
      filterReplayAtCursor(response, cursorMs, view),
      "Replay fixture",
    );
  },
  async getVerification(runId) {
    return parseContract(verificationResponseSchema, getFixture("verification_response"), "Verification fixture");
  },
  async getFoundationStatus() {
    return {
      application: "HELIOGUARD",
      stage: "foundation",
      fixture_only: true,
    };
  },
};
