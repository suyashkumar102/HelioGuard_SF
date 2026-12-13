import { ResearchAdvisories, ResearchRiskSummary, researchRiskName } from "../ResearchRisk";
import ForecastReliability from "../verification/ForecastReliability";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import type { ApiAdapter } from "../../api/adapter";
import UploadForecast from "./UploadForecast";
import type { ResearchRisk, LiveHistory, Observations } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";
import { isUsableFlux, selectObservationRevisions } from "./chart";

import "./liveDashboard.css";

const InteractiveFlux = lazy(() => import("./InteractiveFlux"));

interface LiveViewProps {
  adapter: ApiAdapter;
  now?: () => Date;
}

const systemClock = () => new Date();
const observationRefreshMs = 60_000;
const experimentalRun = "live-goes18-experimental-v1";
const abstentionReasons: Record<string, string> = {
  stale_observations: "Usable XRS-B observations are too old.",
  insufficient_coverage: "Too few usable XRS-B readings in the required windows.",
  missing_model_inputs: "At least one of the trained model’s required features is unavailable.",
  unsupported_source: "The satellite or observation product differs from the tested GOES-18 feed.",
  unverified_excursion_regime: "The experimental transfer was checked on windows without an M-level excursion in the prior 72 hours.",
  compatibility_evidence_invalid: "The compatibility report or model failed the integrity or applicability check.",
  compatibility_evidence_unavailable: "The issue lacks eligible compatibility evidence at its cutoff.",
  research_only_artifact: "The supplied model artifact is restricted to historical research.",
  schema_mismatch: "The artifact and feature definitions do not match.",
  missing_artifact: "A compatible trained model is unavailable.",
};
const windows = [
  [15, "15 minutes"], [60, "1 hour"], [360, "6 hours"], [1440, "24 hours"], [4320, "72 hours"],
] as const;
const utcFormatter = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC", year: "numeric", month: "short", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
});

export function formatUtc(value: string | null | undefined): string {
  if (!value) return "Not provided";
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "Invalid timestamp";
  return utcFormatter.format(date).replace(",", "") + " UTC";
}

export function observationAge(sampleAt: string | null | undefined, now: Date): string {
  if (!sampleAt) return "Not provided";
  const sampleTime = Date.parse(sampleAt);
  if (!Number.isFinite(sampleTime)) return "Invalid timestamp";
  const delta = now.getTime() - sampleTime;
  if (delta < 0) return "Timestamp is in the future";
  const seconds = Math.floor(delta / 1000);
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ${Math.floor((seconds % 3600) / 60)} min`;
  return `${Math.floor(seconds / 86400)} d ${Math.floor((seconds % 86400) / 3600000)} h`;
}

export function percentage(value: number | null | undefined): string {
  return value === null || value === undefined ? "Not provided" : `${(value * 100).toLocaleString(undefined, { maximumFractionDigits: 2 })}%`;
}

function requestLatest(adapter: ApiAdapter, signal: AbortSignal) {
  return adapter.mode === "http" ? adapter.getLatest(signal) : adapter.getLatest();
}

function requestObservations(adapter: ApiAdapter, signal: AbortSignal, end: Date, minutes: number) {
  if (adapter.mode === "fixture") return adapter.getObservations();
  const start = new Date(end.getTime() - minutes * 60_000);
  return adapter.getObservations(start.toISOString(), end.toISOString(), signal);
}

function ProbabilityScale({ probability, reference, risk }: {
  probability: number; reference?: number; risk?: ResearchRisk;
}) {
  return <div className="probability-scale" role="img"
    aria-label={`Forecast ${percentage(probability)} on a 0 to 100% scale${reference == null ? "" : ", reference " + percentage(reference)}`}>
    <div className="probability-track">
      {risk && risk.lower != null && risk.upper != null &&
        <span className="probability-band" style={{ left: risk.lower * 100 + "%", width: (risk.upper - risk.lower) * 100 + "%" }} />}
      <span className="probability-fill" style={{ width: probability * 100 + "%" }} />
      {reference != null && <span className="reference-pin" style={{ left: reference * 100 + "%" }} />}
    </div>
    <div className="probability-ticks">{[0, 25, 50, 75, 100].map(tick => <span key={tick}>{tick}%</span>)}</div>
  </div>;
}

export default function LiveView({ adapter, now = systemClock }: LiveViewProps) {
  const [minutes, setMinutes] = useState(360);
  const latestRequest = useMemo(() => (signal: AbortSignal) => requestLatest(adapter, signal), [adapter]);
  const observationsRequest = useMemo(
    () => (signal: AbortSignal) => requestObservations(adapter, signal, now(), minutes),
    [adapter, now, minutes],
  );
  const latest = useAbortableRequest(latestRequest);
  const record = latest.data?.forecast ?? null;
  const experimental = record?.run_id === experimentalRun;
  const historyRequest = useMemo(() => (signal: AbortSignal) => adapter.mode === "http"
    ? adapter.getLiveHistory(experimentalRun, signal) : Promise.resolve(null), [adapter]);
  const history = useAbortableRequest<LiveHistory | null>(historyRequest, [record?.forecast_id], {
    execute: adapter.mode === "http" && experimental,
  });
  const observationResult = useAbortableRequest<Observations>(observationsRequest);
  const [lastLatestFetch, setLastLatestFetch] = useState<Date | null>(null);
  const [lastObservationFetch, setLastObservationFetch] = useState<Date | null>(null);
  const [clock, setClock] = useState(now);

  useEffect(() => {
    if (latest.status === "success") setLastLatestFetch(now());
  }, [latest.status, latest.data, now]);
  useEffect(() => {
    if (observationResult.status === "success") setLastObservationFetch(now());
  }, [observationResult.status, observationResult.data, now]);
  useEffect(() => {
    const interval = window.setInterval(() => setClock(now()), 1000);
    return () => window.clearInterval(interval);
  }, [now]);

  const runLatest = latest.run;
  const runObservations = observationResult.run;
  const runHistory = history.run;
  useEffect(() => {
    if (adapter.mode !== "http") return;
    const poll = window.setInterval(() => {
      if (document.visibilityState === "hidden") return;
      void runLatest();
      void runObservations();
      if (experimental) void runHistory();
    }, observationRefreshMs);
    return () => window.clearInterval(poll);
  }, [adapter.mode, runLatest, runObservations, runHistory, experimental]);

  const observations = useMemo(() => {
    const cutoff = adapter.mode === "http" ? now().getTime() : Infinity;
    const rows = selectObservationRevisions(observationResult.data?.items ?? [], cutoff);
    const end = adapter.mode === "fixture" && rows.length
      ? Date.parse(rows[rows.length - 1].bucket_end_utc) : cutoff;
    return rows.filter((row) => Date.parse(row.sample_at_utc) >= end - minutes * 60_000);
  }, [observationResult.data, adapter.mode, minutes, now]);
  const latestSample = [...observations].reverse().find((row) => row.band === "xrs_b" && isUsableFlux(row));
  const latestShortBand = [...observations].reverse().find((row) => row.band === "xrs_a" && isUsableFlux(row));
  const latestUsable = latestSample ?? latestShortBand;
  const isHistorical = record !== null && (
    record.mode !== "live" || Date.parse(record.horizon_end_utc) <= clock.getTime()
  );
  const isEarlierIssue = record?.mode === "live"
    && Math.floor(Date.parse(record.nominal_issue_at_utc) / 3_600_000) < Math.floor(clock.getTime() / 3_600_000);
  const unavailable = record?.availability === "unavailable";
  const stale = record?.reason === "stale_observations"
    || record?.quality?.state === "unavailable";
  const degraded = record?.availability === "degraded"
    || record?.quality?.state === "degraded";
  const replayLink = record && Number.isFinite(Date.parse(record.issued_at_utc))
    && Number.isFinite(Date.parse(record.horizon_end_utc)) ? "/replay?" + new URLSearchParams({
    run: record.run_id,
    start: new Date(Math.ceil(Date.parse(record.issued_at_utc) / 1000) * 1000).toISOString(),
    end: new Date(Math.ceil((isHistorical ? Date.parse(record.horizon_end_utc)
      : Math.max(clock.getTime(), Date.parse(record.issued_at_utc)) + 60_000) / 1000) * 1000).toISOString(),
  }) : null;

  const refresh = () => {
    void latest.run();
    void observationResult.run();
    if (experimental) void history.run();
  };

  const probability = unavailable ? null : record?.probability;
  const baseline = record?.baseline;
  const difference = probability != null && baseline ? (probability - baseline.probability) * 100 : null;
  const drivers = [...(record?.explanation?.contributions ?? [])].sort((a, b) => Math.abs(b.value) - Math.abs(a.value));
  const largest = drivers[0];
  const names: Record<string, string> = { background: "Background X-ray level", "recent activity": "Recent solar activity" };
  const driverName = (name: string) => names[name] ?? name.replaceAll("_", " ");

  return (
    <section className="live-monitor" aria-label="Live solar monitoring">
      {adapter.mode === "fixture" && <span className="live-fixture-tag">SYNTHETIC FIXTURE</span>}
      <div className="live-tools">
        <div className="live-status-row" aria-live="polite">
          {latest.status === "loading" && !record && <span className="live-state">Loading latest forecast…</span>}
          {latest.status === "loading" && record && <span className="live-state">Refreshing forecast…</span>}
          {latest.status === "error" && !record && <span className="live-state live-state-error">Forecast request failed: {latest.error.message}</span>}
          {latest.status === "error" && record && <span className="live-state live-state-warning">Refresh failed; retaining last successful forecast.</span>}
          {latest.status === "success" && !record && <span className="live-state">No forecast issue has been recorded.</span>}
          {unavailable && record?.reason !== "missing_artifact" && <span className="live-state live-state-error">Forecast unavailable{record?.reason ? ` · ${abstentionReasons[record.reason] ?? record.reason}` : ""}</span>}
          {stale && <span className="live-state live-state-warning">Observation quality reports stale or unavailable data.</span>}
          {degraded && <span className="live-state live-state-warning">Degraded data quality</span>}
          {isHistorical && <span className="live-state live-state-historical">HISTORICAL FORECAST · not current</span>}
          {(latest.stale || isEarlierIssue) && <span className="live-state live-state-warning">Showing an earlier forecast record</span>}
          {observationResult.status === "loading" && !observationResult.data && <span className="live-state">Loading GOES observations…</span>}
          {observationResult.status === "loading" && observationResult.data && <span className="live-state">Refreshing GOES observations…</span>}
          {observationResult.status === "error" && !observationResult.data && (
            <span className="live-state live-state-error">
              Observation request failed: {observationResult.error.message}
            </span>
          )}
          {observationResult.status === "error" && observationResult.data && (
            <span className="live-state live-state-warning">Observation refresh failed; retaining last successful samples.</span>
          )}
        </div>

        {adapter.mode === "http" && <button type="button" className="upload-shortcut" aria-controls="upload-files" onClick={() => {
          const upload = document.getElementById("upload-files");
          if (upload instanceof HTMLDetailsElement) {
            upload.open = true;
            upload.scrollIntoView({ block: "start" });
            upload.querySelector("summary")?.focus({ preventScroll: true });
          }
        }}>Upload NOAA files</button>}
      </div>
      <div className="live-primary-grid">
        <article className={`live-probability-card${unavailable ? " is-unavailable" : ""}`}>
          {!experimental && adapter.mode === "http" && latest.status === "success" && (!record || record.reason === "missing_artifact") ? (
            <div className="pending-link">
              <h3>Live probability pending validation</h3>
              <p>The research model has only been evaluated on historical data. Live observations are shown separately.</p>
              <a href="/replay">Explore a real forecast →</a>
            </div>
          ) : <>
          <div className="forecast-lead">
            <div className="live-card-label">
              {isHistorical ? "HISTORICAL EVENT PROBABILITY"
                : latest.stale || isEarlierIssue ? "LAST RECORDED EVENT PROBABILITY" : "EVENT PROBABILITY"}
            </div>
            <div className="live-probability" aria-label={record?.probability === 0 ? "0 percent event probability" : undefined}>
              {record && record.availability !== "unavailable" && record.probability !== null
                ? percentage(record.probability)
                : "—"}
            </div>
            {probability != null && probability > 0 && probability <= .5 && <p className="odds">About 1 in {Math.round(1 / probability).toLocaleString()} under comparable conditions</p>}
          </div>
          {probability != null && <ProbabilityScale probability={probability} reference={baseline?.probability} risk={latest.data?.risk} />}
          {baseline && <div className="reference-line">
            <span>Reference forecast <strong>{percentage(baseline.probability)}</strong></span>
            {difference != null && <span title="Percentage points vs. reference">Difference <strong>{difference > 0 ? "+" : ""}{difference.toFixed(1)} pp</strong></span>}
            <small>{baseline.method === "xrs_persistence" ? "Persistence based on the previous day’s X-rays" : baseline.method.replaceAll("_", " ")}</small>
          </div>}
          <p className="live-probability-caption">
            {record?.availability === "unavailable"
              ? "No probability is available for this issue."
              : record?.probability === null || !record
                ? latest.status === "success" ? "No forecast probability provided." : "Awaiting a validated forecast response."
                : `24-hour onset probability issued ${formatUtc(record.issued_at_utc)}.`}
          </p>
          </>}
        </article>
        <div className="forecast-reading">
          {record && latest.data?.risk && <ResearchRiskSummary risk={latest.data.risk} horizonEnd={record.horizon_end_utc} />}
        <section className="trust-panel"><h2>Forecast trust</h2><p>{unavailable ? "Forecast withheld" : degraded ? "Limited by input quality" : record ? "Input quality" : "Awaiting forecast"}{record?.quality && <> · {record.quality.state}</>}</p>
          {record && probability != null && adapter.mode === "http" && <ForecastReliability record={record} probability={probability} adapter={adapter} />}
          {experimental && <small>Experimental forecast · Prospective validation pending · Public warnings disabled</small>}
        </section>
        </div>
      </div>
      {experimental && <ResearchAdvisories items={history.data?.research_advisories ?? []} unavailable={history.status === "error"} />}
      <div className="live-analysis">
        <section className="flux-panel"><h2>GOES X-ray flux</h2><p>Solar X-ray brightness over time · W/m² · logarithmic scale</p>
          <div className="flux-controls">
          <label className="live-window-label">Observation window
            <select value={minutes} onChange={(event) => setMinutes(Number(event.target.value))}>
              {windows.map(([duration, label]) => <option key={duration} value={duration}>{label}</option>)}
            </select>
          </label>
          <button type="button" className="live-refresh" onClick={refresh} disabled={latest.status === "loading" && observationResult.status === "loading"}>
            Refresh
          </button>
          </div>
          <p className="window-note">This window changes the observations below. Each issued forecast covers 24 hours.</p>
          <Suspense fallback={<p>Loading chart…</p>}><InteractiveFlux observations={observations} loading={observationResult.status === "loading"} /></Suspense>
        </section>
        <section className="driver-panel"><h2>Why this forecast?</h2>
          {largest && probability != null ? <>
            <p>Inputs ranked by their effect on the model’s score before calibration.</p>
            <ul>{drivers.map(d => <li key={d.feature_group} data-direction={d.value < 0 ? "down" : "up"}><span>{driverName(d.feature_group)}</span><b>{d.value > 0 ? "+" : ""}{d.value.toFixed(3)}</b>
              <i aria-hidden="true" style={{width: Math.abs(d.value) / (Math.abs(largest.value) || 1) * 100 + "%"}} /></li>)}</ul>
            <p>{largest.value === 0 ? "The recorded inputs had no effect on the score." : <><strong>{driverName(largest.feature_group)}</strong> had the largest effect and {largest.value < 0 ? "lowered" : "raised"} the score.</>}</p>
            {!!record?.applicability?.outside_training_p01_p99.length && <p className="range-note">Some readings fell outside the model’s usual training range. See scientific provenance below.</p>}
            <a href="/explainability">Explore the explanation →</a></> : <p>An issued probability and recorded model contributions are needed to explain the forecast.</p>}
        </section>
      </div>
      {adapter.mode === "http" && <UploadForecast adapter={adapter} formatUtc={formatUtc} />}
      <section className="meaning-strip"><h2>What this means</h2><div><strong>What is predicted?</strong><p>A new M-class or stronger solar flare starting within the forecast’s 24-hour window.</p></div>
        <div><strong>What are we watching?</strong><p>GOES measures the Sun in two X-ray bands. Gaps mark missing or unusable readings.</p></div>
        <div><strong>What happens next?</strong><p>{experimental ? "Hourly forecast attempts are checked against settled event reports when available." : "Explore a historical forecast and its verified outcome in Replay."}</p></div></section>
      {experimental && (
        <details className="science-card live-experimental-section">
          <summary>Recent forecast history</summary>
          {history.status === "error" && <p className="live-state-warning">History refresh failed. {history.data ? "Showing the last successful response." : history.error.message}</p>}
          {history.data?.forecasts.length ? <ForecastHistory history={history.data} /> : <p>Waiting for saved forecast attempts.</p>}
        </details>
      )}
      <details className="provenance-fold"><summary>Scientific provenance</summary>
        <article className="live-provenance-card">
          <h3>Forecast provenance</h3>
          {record ? (
            <dl className="live-details">
              <Detail label="Issued at" value={formatUtc(record.issued_at_utc)} />
              <Detail label="Horizon start / issued" value={formatUtc(record.issued_at_utc)} />
              <Detail label="Horizon end" value={formatUtc(record.horizon_end_utc)} />
              <Detail label="Input cutoff" value={formatUtc(record.input_cutoff_utc)} />
              <Detail label="Forecast input sample" value={formatUtc(record.quality?.latest_sample_at_utc)} />
              <Detail label="Mode / record" value={record.mode} />
              <Detail label="Run" value={record.run_id} />
              <Detail label={experimental ? "Warning status" : "Research risk level"}
                value={experimental ? "Monitor only · no approved notification policy" : record.risk_level ?? "Unavailable"} />
              {experimental && <Detail label="Model version" value={record.bundle_id ?? "Unavailable"} />}
              {experimental && <Detail label="Compatibility report SHA-256" value={record.experimental_compatibility_sha256 ?? "Unavailable"} />}
              <Detail label="Calibration state" value={experimental && record.calibration_state ? "Historical sigmoid calibration" : record.calibration_state ?? "Not provided"} />
              <Detail label="Availability reason" value={record.reason ?? "Not provided"} />
              {!!record.applicability?.outside_training_p01_p99.length && <Detail label="Outside the central 98% of training values" value={record.applicability.outside_training_p01_p99.join(", ")} />}
              <Detail label="Raw model score" value={record.explanation
                ? `${record.explanation.output_value.toFixed(3)} (${record.explanation.scale.replaceAll("_", " ")})`
                : "Unavailable"} />
            </dl>
          ) : (
            <p className="live-muted">{latest.status === "error" ? "Forecast record unavailable because the request failed." : "No forecast provenance is available."}</p>
          )}
        </article>
      <dl className="live-observation-row">
        <Detail label="GOES product" value={latestUsable ? `${latestUsable.product_id} · ${latestUsable.satellite_id}` : "Not provided"} />
        <Detail label="Latest usable XRS-B sample (UTC)" value={formatUtc(latestSample?.sample_at_utc)} />
        <Detail label="Latest usable XRS-A sample (UTC)" value={formatUtc(latestShortBand?.sample_at_utc)} />
        <Detail label={latestSample ? "XRS-B bucket age" : "XRS-A bucket age"} value={observationAge(latestUsable?.bucket_end_utc, clock)} />
        <Detail label={latestSample ? "XRS-B local receipt (UTC)" : "XRS-A local receipt (UTC)"}
          value={latestUsable?.availability_basis === "observed" ? formatUtc(latestUsable.first_seen_at_utc) : "Not provided"} />
        {latestUsable?.published_at_utc && <Detail label="Provider publication (UTC)" value={formatUtc(latestUsable.published_at_utc)} />}
        <Detail label="Forecast input quality" value={record?.quality?.state ?? "Not provided"} />
        <Detail label="Browser last fetched observations (UTC)" value={formatUtc(lastObservationFetch?.toISOString())} />
      </dl>

      </details>
      <footer className="live-monitor-footer">
        {adapter.mode === "http" && replayLink && <a href={replayLink}>Forecast history and advisories</a>}
        <span>
          {latest.status === "success" ? "Latest response received" : "Latest response status"}: {formatUtc(lastLatestFetch?.toISOString())}
        </span>
        {latest.data?.empty_reason && <span>No forecast reason: {latest.data.empty_reason}</span>}
        {observationResult.data?.next_cursor && <span>More samples available in paginated response.</span>}
      </footer>
    </section>
  );
}

function ForecastHistory({ history }: { history: LiveHistory }) {
  const outcomes = new Map(history.outcomes.map(row => [row.forecast_id, row]));
  return (
    <>
    <div className="study-table-scroll">
      <table className="science-table">
        <caption>Hourly attempts from the experimental run, newest first</caption>
        <thead><tr><th scope="col">Issued (UTC)</th><th scope="col">Probability</th><th scope="col">Research risk</th><th scope="col">Prospective verification</th></tr></thead>
        <tbody>{[...history.forecasts].reverse().map(forecast => {
          const risk = history.risk_by_forecast?.[forecast.forecast_id];
          const outcome = outcomes.get(forecast.forecast_id)?.label;
          const result = outcome?.state === "verified" ? (outcome.y === 1 ? "M1.0+ onset" : "No M1.0+ onset")
            : outcome?.state === "unverifiable" ? "Unverifiable"
              : forecast.probability === null ? "No trustworthy forecast available" : "Waiting for confirmed event reports";
          return <tr key={forecast.forecast_id}>
            <th scope="row">{formatUtc(forecast.issued_at_utc)}</th>
            <td>{percentage(forecast.probability)}</td>
            <td>{risk ? researchRiskName(risk) : "Unavailable"}{risk?.trend && risk.trend !== "unavailable" && <> · {risk.trend}</>}</td>
            <td>{result}</td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    </>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div className="live-detail">
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
