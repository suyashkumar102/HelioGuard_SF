import { ResearchRiskSummary } from "../ResearchRisk";
import DriverExperiment from "./DriverExperiment";
import ForecastLab from "./ForecastLab";
import { useMemo } from "react";
import type { ApiAdapter } from "../../api/adapter";
import type { ForecastRecord } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";
import { formatUtc, percentage } from "../live/LiveView";
import "./explainability.css";

interface ExplainabilityViewProps {
  adapter: ApiAdapter;
}

type Contribution = NonNullable<ForecastRecord["explanation"]>["contributions"][number];

const knownGroups: Record<string, { label: string; description: string }> = {
  background: {
    label: "Background X-ray flux",
    description: "Typical and low X-ray levels over the past 6 to 72 hours.",
  },
  "recent activity": {
    label: "Recent solar activity",
    description: "Recent X-ray peaks and counts of M-level excursions.",
  },
};

function groupLabel(name: string) {
  return knownGroups[name]?.label ?? name.replaceAll("_", " ");
}

function forecastContext(record: ForecastRecord, isFixture: boolean) {
  if (isFixture) return "Synthetic fixture";
  if (record.mode === "illustration") return "Illustrative forecast";
  if (record.mode === "hindcast") return "Historical forecast";
  if (Date.parse(record.horizon_end_utc) <= Date.now()) return "Past live forecast";
  return record.applicability?.scope === "experimental_live" ? "Experimental live forecast" : "Live forecast";
}

function ContributionChart({ contributions }: { contributions: Contribution[] }) {
  const max = Math.max(...contributions.map(({ value }) => Math.abs(value)));
  return (
    <ol className="why-drivers" aria-label="Forecast drivers, strongest first">
      {contributions.map((item) => {
        const direction = item.value < 0 ? "lower" : item.value > 0 ? "higher" : "neutral";
        const description = knownGroups[item.feature_group]?.description;

        return (
          <li key={item.feature_group} className="why-driver" data-direction={direction}>
            <div className="why-driver-label">
              <h3>{groupLabel(item.feature_group)}</h3>
              {description && <p>{description}</p>}
            </div>
            <div className="why-driver-effect">
              <span className="why-driver-direction">
                <span aria-hidden="true">{direction === "lower" ? "↓" : direction === "higher" ? "↑" : "·"}</span>
                {direction === "lower" ? "Lowered the score" : direction === "higher" ? "Raised the score" : "No effect"}
              </span>
              <span className="why-driver-track" aria-hidden="true">
                <span
                  className="why-driver-bar"
                  style={{ width: max > 0 ? `${Math.abs(item.value) / max * 50}%` : "0%" }}
                />
              </span>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function ModelDetails({ record }: { record: ForecastRecord }) {
  const explanation = record.explanation;
  const scale = explanation?.scale === "log_odds" ? "log odds" : "raw margin";

  return (
    <details className="why-model">
      <summary>Model details and raw scores</summary>
      {explanation && (
        <p>
          The model adds the signed contributions to its starting score on the {scale} scale. These values describe the
          model's behavior and cannot be read as percentage-point changes in the forecast.
        </p>
      )}
      <dl className="why-metadata">
        <div><dt>Forecast ID</dt><dd>{record.forecast_id}</dd></div>
        <div><dt>Run ID</dt><dd>{record.run_id}</dd></div>
        {record.bundle_id && <div><dt>Model bundle</dt><dd>{record.bundle_id}</dd></div>}
        <div><dt>Input cutoff</dt><dd>{formatUtc(record.input_cutoff_utc)}</dd></div>
        <div><dt>Forecast window ends</dt><dd>{formatUtc(record.horizon_end_utc)}</dd></div>
        {record.quality && <div><dt>Input quality</dt><dd>{record.quality.state}</dd></div>}
        {record.calibration_state && (
          <div><dt>Calibration</dt><dd>{record.calibration_state === "validated" ? "Applied" : "Identity mapping"}</dd></div>
        )}
        {explanation && (
          <>
            <div><dt>Starting score</dt><dd>{explanation.base_value}</dd></div>
            <div><dt>Raw output score</dt><dd>{explanation.output_value}</dd></div>
            {explanation.contributions.map((item) => (
              <div key={item.feature_group}>
                <dt>{groupLabel(item.feature_group)}</dt>
                <dd>
                  {item.value > 0 ? "+" : ""}{item.value}
                  {item.display_value != null && (
                    <span> · Observed {item.display_value}{item.display_unit ? ` ${item.display_unit}` : ""}</span>
                  )}
                </dd>
              </div>
            ))}
          </>
        )}
        {record.applicability?.outside_training_p01_p99.length ? (
          <div>
            <dt>Outside typical training ranges</dt>
            <dd>{record.applicability.outside_training_p01_p99.join(", ")}</dd>
          </div>
        ) : null}
      </dl>
    </details>
  );
}

export default function ExplainabilityView({ adapter }: ExplainabilityViewProps) {
  if (adapter.mode === "http" && adapter.getForecastLab) return <ForecastLab adapter={adapter} />;
  return <FixtureExplanation adapter={adapter} />;
}

function FixtureExplanation({ adapter }: ExplainabilityViewProps) {
  const request = useMemo(() => (signal: AbortSignal) => (
    adapter.mode === "http" ? adapter.getLatest(signal) : adapter.getLatest()
  ), [adapter]);
  const latest = useAbortableRequest(request);
  const record = latest.data?.forecast ?? null;
  const explanation = record?.explanation;
  const drivers = [...(explanation?.contributions ?? [])].sort((a, b) => Math.abs(b.value) - Math.abs(a.value));
  const strongest = drivers[0];
  const showDrivers = record?.availability !== "unavailable" && record?.probability != null && drivers.length > 0;
  const noDrivers = latest.status === "success" && !showDrivers;

  return (
    <section className="why-forecast" aria-label="Forecast explanation">
      {latest.status === "loading" && !record && <p className="why-state" role="status">Loading forecast explanation…</p>}
      {latest.status === "error" && (
        <p className="why-state why-state--error" role="status">
          {record ? "Refresh failed. Showing the last successful explanation." : "Could not load the forecast explanation."}
        </p>
      )}

      {record && record.availability !== "unavailable" && record.probability !== null && (
        <article className="why-summary" aria-labelledby="why-probability-label">
          <div className="why-summary-primary">
            <p className="why-context" data-fixture={adapter.mode === "fixture"}>
              {forecastContext(record, adapter.mode === "fixture")}
            </p>
            <strong className="why-probability">{percentage(record.probability)}</strong>
            <h2 id="why-probability-label">Chance of a new M-class or stronger flare within 24 hours</h2>
            <p className="why-issued">
              Issued <time dateTime={record.issued_at_utc}>{formatUtc(record.issued_at_utc)}</time>
              {record.availability === "degraded" && " · Degraded input quality"}
            </p>
            {latest.data?.risk && <ResearchRiskSummary risk={latest.data.risk} horizonEnd={record.horizon_end_utc} />}
          </div>
          {record.baseline && (
            <div className="why-baseline">
              <div>
                <h3>Reference forecast</h3>
                <p>{record.baseline.method === "xrs_persistence" ? "Based on whether X-ray flux reached M-class in the previous 24 hours." : record.baseline.method.replaceAll("_", " ")}</p>
              </div>
              <strong>{percentage(record.baseline.probability)}</strong>
            </div>
          )}
        </article>
      )}

      {showDrivers && (
        <article className="why-effects" aria-labelledby="why-effects-title">
          <header>
            <h2 id="why-effects-title">What moved the model score</h2>
            <p>
              {strongest.value === 0
                ? "The available inputs contributed no change to the model score."
                : <><strong>{groupLabel(strongest.feature_group)}</strong> had the largest effect and {strongest.value < 0 ? "lowered" : "raised"} the score.</>}
            </p>
          </header>
          <ContributionChart contributions={drivers} />
        </article>
      )}

      {noDrivers && (
        <article className="why-state" aria-labelledby="why-unavailable-title">
          {adapter.mode === "fixture" && !record && <p className="why-context" data-fixture="true">Synthetic fixture</p>}
          <h2 id="why-unavailable-title">{record ? "Explanation unavailable" : "No forecast is available to explain."}</h2>
          <p>See how solar readings influenced a verified historical forecast in Replay.</p>
          <a className="guide-action" href="/replay">Explore a real forecast <span aria-hidden="true">→</span></a>
        </article>
      )}

      {record && <DriverExperiment record={record} />}
      {record && <ModelDetails record={record} />}
    </section>
  );
}
