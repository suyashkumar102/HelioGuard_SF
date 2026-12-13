import { useEffect, useMemo, useState, type FormEvent } from "react";
import type { ApiAdapter } from "../../api/adapter";
import { getReplayFixtureRange } from "../../api/fixtures";
import { filterReplayAtCursor } from "../../api/replay";
import type { Replay } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";
import { formatUtc } from "../live/LiveView";
import { ResearchRiskSummary } from "../ResearchRisk";
import EarthDaylight from "./EarthDaylight";
import ReplayTimeline from "./ReplayTimeline";

const replayStepMs = 60 * 60 * 1000;
const playbackDelayMs = 1000;

interface ReplayViewProps {
  adapter: ApiAdapter;
}

interface CursorRange {
  startMs: number;
  endMs: number;
}

interface ReplayLoad {
  key: string;
  replay?: Replay;
  error?: Error;
}

export default function ReplayView({ adapter }: ReplayViewProps) {
  const fixtureRange = useMemo(
    () => adapter.mode === "fixture" ? getReplayFixtureRange() : null,
    [adapter],
  );
  const query = new URLSearchParams(window.location.search);
  const [runIdInput, setRunIdInput] = useState(fixtureRange?.runId ?? query.get("run")?.trim() ?? "");
  const [startInput, setStartInput] = useState(fixtureRange?.start ?? query.get("start") ?? "");
  const [endInput, setEndInput] = useState(fixtureRange?.end ?? query.get("end") ?? "");
  const [activeRunId, setActiveRunId] = useState(runIdInput);
  const [range, setRange] = useState<CursorRange | null>(() => {
    const startMs = parseUtcInput(startInput);
    const endMs = parseUtcInput(endInput);
    return runIdInput && startMs !== null && endMs !== null && endMs > startMs && (endMs - startMs) % 1000 === 0
      ? { startMs, endMs } : null;
  });
  const [cursorMs, setCursorMs] = useState<number | null>(range?.startMs ?? null);
  const [rangeError, setRangeError] = useState<string | null>(null);
  const [view, setView] = useState<Replay["view"]>("as_issued");
  const [playing, setPlaying] = useState(false);
  const [requestRevision, setRequestRevision] = useState(0);

  const asOf = cursorMs === null ? "" : new Date(cursorMs).toISOString();
  const queryKey = JSON.stringify([activeRunId.trim(), cursorMs, view, requestRevision]);
  const canRequest = Boolean(
    range
    && cursorMs !== null
    && cursorMs >= range.startMs
    && cursorMs <= range.endMs
    && activeRunId.trim(),
  );

  const request = useMemo(
    () => async (signal: AbortSignal): Promise<ReplayLoad> => {
      try {
        if (cursorMs === null || !activeRunId.trim()) throw new Error("Choose a replay run and UTC cursor first.");
        const replay = adapter.mode === "fixture"
          ? await adapter.getReplay(activeRunId.trim(), asOf, view)
          : await adapter.getReplay(activeRunId.trim(), asOf, view, signal);
        if (
          replay.run_id !== activeRunId.trim()
          || replay.view !== view
          || Date.parse(replay.as_of_utc) !== cursorMs
        ) {
          throw new Error("Replay response provenance does not match the selected run, cursor and view.");
        }
        return { key: queryKey, replay: filterReplayAtCursor(replay, cursorMs, view) };
      } catch (error) {
        if (signal.aborted) throw error;
        return {
          key: queryKey,
          error: error instanceof Error ? error : new Error(String(error)),
        };
      }
    },
    [adapter, activeRunId, asOf, cursorMs, queryKey, view],
  );
  const result = useAbortableRequest(request, [queryKey], { execute: canRequest });
  const currentLoad = result.data?.key === queryKey ? result.data : null;
  const replay = currentLoad?.replay ?? null;
  const requestError = currentLoad?.error ?? null;
  const loading = canRequest && currentLoad === null;

  useEffect(() => {
    if (!playing || !range || cursorMs === null) return;
    if (cursorMs >= range.endMs) {
      setPlaying(false);
      return;
    }
    if (loading) return;
    if (!currentLoad?.replay || currentLoad.error) {
      setPlaying(false);
      return;
    }

    const timer = window.setTimeout(() => {
      setCursorMs((current) => current === null ? null : Math.min(range.endMs, current + replayStepMs));
    }, playbackDelayMs);
    return () => window.clearTimeout(timer);
  }, [cursorMs, currentLoad, loading, playing, range]);

  function selectCursor(value: number) {
    if (!range) return;
    setPlaying(false);
    setView("as_issued");
    setCursorMs(Math.max(range.startMs, Math.min(range.endMs, value)));
  }

  function applyHttpRange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const startMs = parseUtcInput(startInput);
    const endMs = parseUtcInput(endInput);
    const normalizedRunId = runIdInput.trim();
    if (!normalizedRunId) {
      setRangeError("Enter a replay run ID.");
      return;
    }
    if (startMs === null || endMs === null) {
      setRangeError("Enter both timestamps as UTC ISO 8601 values ending in Z.");
      return;
    }
    if (endMs <= startMs) {
      setRangeError("The UTC end time must be later than the start time.");
      return;
    }
    if ((endMs - startMs) % 1000 !== 0) {
      setRangeError("The UTC window must align to whole-second scrubber steps.");
      return;
    }

    setRangeError(null);
    setActiveRunId(normalizedRunId);
    setRange({ startMs, endMs });
    setStartInput(new Date(startMs).toISOString());
    setEndInput(new Date(endMs).toISOString());
    setCursorMs(startMs);
    setView("as_issued");
    setPlaying(false);
  }

  const moveByStep = (direction: -1 | 1) => {
    if (cursorMs !== null) selectCursor(cursorMs + direction * replayStepMs);
  };
  const canMovePrevious = Boolean(range && cursorMs !== null && cursorMs > range.startMs);
  const canMoveNext = Boolean(range && cursorMs !== null && cursorMs < range.endMs);
  const rangeReady = Boolean(range && cursorMs !== null);
  const currentCursor = cursorMs === null ? null : new Date(cursorMs).toISOString();
  const provenance = adapter.mode === "http" && replay && (replay.forecasts.some(f => f.mode === "live") || replay.run_id === "live-goes-xrs-v0")
    ? "LIVE NOAA HISTORY" : replay ? provenanceLabel(replay.replay_kind) : null;
  const hasReplayRecords = Boolean(
    replay
    && (replay.observations.length || replay.forecasts.length || replay.advisories.length || replay.outcomes.length),
  );

  return (
    <section className="replay-monitor" aria-label="Historical forecast replay">
      <div className="replay-stage">
        <EarthDaylight cursorMs={cursorMs} />
        <div className="replay-settings">
          <header className="replay-monitor-header">
            <div className="replay-header-tags">
              {adapter.mode === "fixture" && <span className="replay-fixture-tag">SYNTHETIC FIXTURE</span>}
              {provenance && <span className="replay-kind-tag">{provenance}</span>}
              {view === "as_issued"
                ? <span className="replay-view-tag">AS-ISSUED · OUTCOMES HIDDEN</span>
                : <span className="replay-view-tag is-scored">SCORED VIEW · EXPLICIT REQUEST</span>}
            </div>
          </header>

          {adapter.mode === "fixture" && fixtureRange && (
            <p className="replay-run-provenance">
              Synthetic run <strong>{fixtureRange.runId}</strong> · fixture window {formatUtc(fixtureRange.start)} — {formatUtc(fixtureRange.end)}
            </p>
          )}

          {rangeReady && range && cursorMs !== null && (
            <section className="replay-controls" aria-label="Replay timeline controls">
              <div className="replay-cursor-heading">
                <div>
                  <span className="replay-current-label">CURRENT REPLAY CURSOR</span>
                  <output htmlFor="replay-cursor" className="replay-current-time" aria-live="polite">
                    <time dateTime={currentCursor ?? undefined}>{currentCursor}</time>
                  </output>
                  <span className="replay-current-readable">{formatUtc(currentCursor)}</span>
                </div>
                <span className="replay-step-note">Playback steps by 1 hour · Arrow keys step by 1 second</span>
              </div>

              <label htmlFor="replay-cursor" className="replay-scrubber-label">Select historical cursor timestamp (UTC)</label>
              <input
                id="replay-cursor"
                className="replay-scrubber"
                type="range"
                min={range.startMs}
                max={range.endMs}
                step={1000}
                value={cursorMs}
                aria-valuetext={formatUtc(currentCursor)}
                onChange={(event) => selectCursor(Number(event.currentTarget.value))}
              />
              <div className="replay-range-labels" aria-hidden="true">
                <span>{formatUtc(new Date(range.startMs).toISOString())}</span>
                <span>{formatUtc(new Date(range.endMs).toISOString())}</span>
              </div>

              <div className="replay-playback-controls">
                <button type="button" className="replay-control-button" onClick={() => moveByStep(-1)} disabled={!canMovePrevious}>
                  Previous step
                </button>
                <button
                  type="button"
                  className="replay-control-button replay-play-button"
                  onClick={() => {
                    if (playing) setPlaying(false);
                    else {
                      setView("as_issued");
                      setPlaying(true);
                    }
                  }}
                  disabled={!playing && !canMoveNext}
                  aria-pressed={playing}
                >
                  {playing ? "Pause" : "Play"}
                </button>
                <button type="button" className="replay-control-button" onClick={() => moveByStep(1)} disabled={!canMoveNext}>
                  Next step
                </button>
              </div>

              <div className="replay-view-controls" role="group" aria-label="Replay information view">
                <button
                  type="button"
                  className="replay-view-button"
                  aria-pressed={view === "as_issued"}
                  onClick={() => {
                    setPlaying(false);
                    setView("as_issued");
                  }}
                >
                  As-issued
                </button>
                <button
                  type="button"
                  className="replay-view-button"
                  aria-pressed={view === "scored"}
                  onClick={() => {
                    setPlaying(false);
                    setView("scored");
                    setRequestRevision((revision) => revision + 1);
                  }}
                >
                  {view === "scored" ? "Refresh scored results" : "Request scored results"}
                </button>
                {view === "scored" && <p>Scored outcomes are shown only when returned by this cursor’s explicit server request and eligible by their documented maturity timestamps.</p>}
              </div>
            </section>
          )}

          {adapter.mode === "http" && (
            <form className="replay-query-form" onSubmit={applyHttpRange}>
              <label>
                Replay run ID
                <input
                  type="text"
                  value={runIdInput}
                  onChange={(event) => setRunIdInput(event.target.value)}
                  placeholder="Known run ID from the replay service"
                  autoComplete="off"
                />
              </label>
              <label>
                Window start (UTC ISO 8601)
                <input
                  type="text"
                  value={startInput}
                  onChange={(event) => setStartInput(event.target.value)}
                  placeholder="2020-01-01T12:00:00Z"
                  autoComplete="off"
                />
              </label>
              <label>
                Window end (UTC ISO 8601)
                <input
                  type="text"
                  value={endInput}
                  onChange={(event) => setEndInput(event.target.value)}
                  placeholder="2020-01-02T12:00:00Z"
                  autoComplete="off"
                />
              </label>
              <button type="submit" className="replay-control-button">Load replay window</button>
              {rangeError && <p className="replay-error" role="alert">{rangeError}</p>}
            </form>
          )}
        </div>
      </div>

      <div className="replay-request-status" aria-live="polite">
        {adapter.mode === "http" && !rangeReady && (
          <p>Enter a known run ID and UTC window to request replay. The v0 API has no run-discovery operation.</p>
        )}
        {loading && <p>Loading replay for {formatUtc(currentCursor)}…</p>}
        {requestError && <p className="replay-error" role="alert">Replay request failed: {requestError.message}</p>}
        {replay && !hasReplayRecords && <p>No replay data is available at this cursor.</p>}
        {replay && hasReplayRecords && (
          <p>
            {replay.observations.length} observation samples · {replay.forecasts.length} forecast records · {replay.advisories.length} advisories ·             {replay.outcomes.length} outcomes visible at this cursor
          </p>
        )}
      </div>

      {replay && cursorMs !== null && range && (
        <ReplayTimeline
          replay={replay}
          cursorMs={cursorMs}
          rangeStartMs={range.startMs}
          rangeEndMs={range.endMs}
        />
      )}

      {replay && (
        <div className="replay-record-grid">
          <section className="replay-record-panel" aria-labelledby="replay-observations-title">
            <h2 id="replay-observations-title">GOES observations</h2>
            {replay.observations.length ? (
              <ObservationTable key={queryKey} observations={replay.observations} />
            ) : <p>No eligible observation samples at this cursor.</p>}
          </section>

          <section className="replay-record-panel" aria-labelledby="replay-forecasts-title">
            <h2 id="replay-forecasts-title">Forecast issues and baselines</h2>
            {replay.forecasts.length ? (
              <ul className="replay-record-list">
                {[...replay.forecasts].reverse().map((forecast) => (
                  <li key={forecast.forecast_id}>
                    <strong>{formatUtc(forecast.issued_at_utc)}</strong>
                    <span>{forecast.mode} · {forecast.availability}{forecast.reason ? ` · ${forecast.reason}` : ""}</span>
                    <span>
                      Event probability: {forecast.availability === "unavailable"
                        ? "Unavailable"
                        : forecast.probability === null ? "Not provided" : formatProbability(forecast.probability)}
                    </span>
                    <span>
                      Baseline: {forecast.availability !== "unavailable" && forecast.baseline
                        ? `${forecast.baseline.method} · ${formatProbability(forecast.baseline.probability)}`
                        : "Not provided"}
                    </span>
                    <span>Input cutoff: {formatUtc(forecast.input_cutoff_utc)} · Horizon ends: {formatUtc(forecast.horizon_end_utc)}</span>
                    {replay.risk_by_forecast?.[forecast.forecast_id] &&
                      <ResearchRiskSummary risk={replay.risk_by_forecast[forecast.forecast_id]} horizonEnd={forecast.horizon_end_utc} />}
                    {forecast.applicability?.scope === "hindcast_only" && (
                      <details className="research-explanation">
                        <summary>Research model and forecast drivers</summary>
                        <p>Retrospective GOES-18 reconstruction · {forecast.calibration_state} mapping</p>
                        <p>Bundle {forecast.bundle_id}</p>
                        <p>Input quality {forecast.quality?.state} · XRS-B 15-minute coverage {forecast.quality?.coverage_by_band.xrs_b == null
                          ? "unavailable" : formatProbability(forecast.quality.coverage_by_band.xrs_b)}
                          {forecast.quality?.latest_age_minutes != null && ` · latest bucket closed ${forecast.quality.latest_age_minutes.toFixed(1)} min before issue`}</p>
                        {forecast.applicability.outside_training_p01_p99.length > 0 && (
                          <p>Outside the training 1st–99th percentile range · {forecast.applicability.outside_training_p01_p99.join(", ")}</p>
                        )}
                        {forecast.applicability.imputed_features.length > 0 && (
                          <p>Training medians used for {forecast.applicability.imputed_features.join(", ")}</p>
                        )}
                        {forecast.explanation && (
                          <>
                            <p>Raw log-odds before calibration · base {forecast.explanation.base_value.toFixed(3)} · output {forecast.explanation.output_value.toFixed(3)}</p>
                            {forecast.explanation.contributions.map((item) => (
                              <p key={item.feature_group}>{item.feature_group} {item.value >= 0 ? "+" : ""}{item.value.toFixed(3)}</p>
                            ))}
                            <p>Positive contributions raise the raw score. These associations describe the model.</p>
                          </>
                        )}
                      </details>
                    )}
                  </li>
                ))}
              </ul>
            ) : <p>No forecast issues are available at this cursor.</p>}
          </section>

          <section className="replay-record-panel" aria-labelledby="replay-advisories-title">
            <h2 id="replay-advisories-title">Advisories</h2>
            {replay.advisories.length ? (
              <ul className="replay-record-list">
                {replay.advisories.map((advisory) => (
                  <li key={advisory.advisory_id}>
                    <strong>{formatUtc(advisory.triggered_at_utc)}</strong>
                    <span>{advisory.state} · episode {advisory.episode_id}</span>
                    {advisory.reason && <span>{advisory.reason}</span>}
                  </li>
                ))}
              </ul>
            ) : <p>No advisories are available at this cursor.</p>}
          </section>

          <section className="replay-record-panel" aria-labelledby="replay-outcomes-title">
            <h2 id="replay-outcomes-title">Scored outcomes</h2>
            {view === "as_issued" ? (
              <p>Outcomes are hidden in as-issued mode. Request scored results explicitly for this cursor to see server-permitted outcomes.</p>
            ) : replay.outcomes.length ? (
              <ul className="replay-record-list">
                {replay.outcomes.map((outcome) => (
                  <li key={`${outcome.forecast_id}-${outcome.outcome_revision}`}>
                    <strong>{outcome.label.state} · {formatUtc(outcome.verified_at_utc)}</strong>
                    <span>Forecast {outcome.forecast_id} · outcome revision {outcome.outcome_revision}</span>
                    <span>Label y: {outcome.label.y === null ? "Not provided" : outcome.label.y}</span>
                    <span>Horizon end: {formatUtc(outcome.label.horizon_end_utc)} · mature: {formatUtc(outcome.label.mature_at_utc)}</span>
                    {outcome.label.reason && <span>{outcome.label.reason}</span>}
                  </li>
                ))}
              </ul>
            ) : <p>No outcome is available or visible from the service for this cursor.</p>}
          </section>
        </div>
      )}

    </section>
  );
}

function parseUtcInput(value: string): number | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/.test(value)) return null;
  const milliseconds = Date.parse(value);
  return Number.isFinite(milliseconds) ? milliseconds : null;
}

function ObservationTable({ observations }: { observations: Replay["observations"] }) {
  const [page, setPage] = useState(0);
  const pageSize = 40;
  const end = observations.length - page * pageSize;
  const start = Math.max(0, end - pageSize);
  const rows = observations.slice(start, end);
  return (
    <>
      {observations.some((row) => row.availability_basis === "reconstructed")
        && <p>Archive observation availability uses a reconstruction assumption.</p>}
      <div className="replay-table-scroll">
        <table>
          <thead><tr><th>Sample (UTC)</th><th>Band</th><th>Flux (W/m²)</th><th>Availability</th><th>Quality / revision</th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={`${row.product_id}-${row.satellite_id}-${row.band}-${row.sample_at_utc}`}>
                <td>{formatUtc(row.sample_at_utc)}</td>
                <td>{row.band === "xrs_a" ? "XRS-A · 0.5–4 Å" : "XRS-B · 1–8 Å"}</td>
                <td>{row.flux_w_m2 === null ? "Not provided" : row.flux_w_m2.toExponential()}</td>
                <td>{row.availability_basis} · {formatUtc(row.available_at_utc)}</td>
                <td>{row.quality_flags.join(", ") || "Unflagged"} · rev. {row.revision}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {observations.length > pageSize && (
        <div className="replay-table-pagination">
          <button type="button" className="replay-control-button" onClick={() => setPage(page + 1)} disabled={start === 0}>Older rows</button>
          <span>{start + 1}–{end} of {observations.length}</span>
          <button type="button" className="replay-control-button" onClick={() => setPage(page - 1)} disabled={page === 0}>Newer rows</button>
        </div>
      )}
    </>
  );
}

function formatProbability(value: number): string {
  return `${(value * 100).toLocaleString(undefined, { maximumFractionDigits: 2 })}%`;
}

function provenanceLabel(kind: Replay["replay_kind"]): string {
  switch (kind) {
    case "archive": return "ARCHIVE DATA";
    case "hindcast": return "HINDCAST DATA";
    case "illustration": return "ILLUSTRATIVE DATA";
  }
}
