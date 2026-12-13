import type { Replay } from "./types/contracts";

export function filterReplayAtCursor(replay: Replay, cursorMs: number, view: Replay["view"]): Replay {
  const observationsBySample = new Map<string, Replay["observations"][number]>();
  const observations = replay.observations
    .filter((observation) =>
      timestampIsAtOrBefore(observation.sample_at_utc, cursorMs)
      && timestampIsAtOrBefore(observation.bucket_end_utc, cursorMs)
      && timestampIsAtOrBefore(observation.available_at_utc, cursorMs),
    )
    .sort((left, right) => left.revision - right.revision);

  for (const observation of observations) {
    const key = [
      observation.product_id,
      observation.satellite_id,
      observation.band,
      observation.sample_at_utc,
    ].join("\u0000");
    const current = observationsBySample.get(key);
    if (!current || observation.revision > current.revision) observationsBySample.set(key, observation);
  }

  const forecasts = replay.forecasts.filter((forecast) =>
    timestampIsAtOrBefore(forecast.issued_at_utc, cursorMs),
  );
  const forecastsById = new Map(forecasts.map((forecast) => [forecast.forecast_id, forecast]));

  return {
    ...replay,
    observations: [...observationsBySample.values()].sort((left, right) =>
      Date.parse(left.sample_at_utc) - Date.parse(right.sample_at_utc)
      || left.band.localeCompare(right.band),
    ),
    forecasts,
    ...(replay.risk_by_forecast && {
      risk_by_forecast: Object.fromEntries(Object.entries(replay.risk_by_forecast)
        .filter(([forecastId]) => forecastsById.has(forecastId))),
    }),
    advisories: replay.advisories.filter((advisory) =>
      forecastsById.has(advisory.forecast_id) && timestampIsAtOrBefore(advisory.triggered_at_utc, cursorMs),
    ),
    outcomes: view === "scored"
      ? replay.outcomes.filter((outcome) => {
        const label = outcome.label;
        const forecast = forecastsById.get(outcome.forecast_id);
        return forecast
          && label.issue_id === forecast.issue_id && label.target_id === forecast.target_id
          && Date.parse(label.horizon_end_utc) === Date.parse(forecast.horizon_end_utc)
          && label.state !== "pending"
          && label.mature_at_utc !== null
          && timestampIsAtOrBefore(label.horizon_end_utc, cursorMs)
          && timestampIsAtOrBefore(label.mature_at_utc, cursorMs)
          && timestampIsAtOrBefore(outcome.verified_at_utc, cursorMs);
      })
      : [],
  };
}

function timestampIsAtOrBefore(value: string, cursorMs: number): boolean {
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) && timestamp <= cursorMs;
}
