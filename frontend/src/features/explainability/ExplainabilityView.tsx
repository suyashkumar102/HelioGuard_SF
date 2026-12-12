import { useMemo } from "react";
import type { ApiAdapter } from "../../api/adapter";
import type { ForecastRecord } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";
import { formatUtc, percentage } from "../live/LiveView";

interface ExplainabilityViewProps {
  adapter: ApiAdapter;
}

function requestLatest(adapter: ApiAdapter, signal: AbortSignal) {
  return adapter.mode === "http" ? adapter.getLatest(signal) : adapter.getLatest();
}

export default function ExplainabilityView({ adapter }: ExplainabilityViewProps) {
  const request = useMemo(() => (signal: AbortSignal) => requestLatest(adapter, signal), [adapter]);
  const latest = useAbortableRequest(request);
  const record: ForecastRecord | null = latest.data?.forecast ?? null;
  const explanation = record?.explanation ?? null;
  const contributions = explanation?.contributions ?? [];
  const positive = contributions.filter((item) => item.value > 0);
  const negative = contributions.filter((item) => item.value < 0);
  const maxAbs = Math.max(1, ...contributions.map((item) => Math.abs(item.value)));

  return (
    <section className="science-view explainability-view" aria-label="Explainable AI predictions">
      <header className="science-view-header">
        <div>
          <span className="science-kicker">LOCAL EXPLANATION · {explanation?.scale === "log_odds" ? "LOG-ODDS SCALE" : explanation?.scale === "raw_margin" ? "RAW-MARGIN SCALE" : "SCALE NOT PROVIDED"}</span>
          <p>Why a particular forecast was generated. This is model behavior, not proof of physical causation.</p>
        </div>
        {adapter.mode === "fixture" && <span className="science-fixture-tag">SYNTHETIC FIXTURE</span>}
      </header>
      {adapter.mode === "http" && latest.status === "success" && !explanation && (
        <article className="science-card pending-link">
          <h2>{!record || record.reason === "missing_artifact" ? "Live probability pending validation" : "No live explanation available"}</h2>
          <p>See how recent solar activity and background flux influenced a historical forecast.</p>
          <a href="/replay">Explore a real forecast →</a>
        </article>
      )}

      {latest.status === "loading" && !record && <p className="science-state">Loading forecast explanation…</p>}
      {latest.status === "error" && !record && <p className="science-state science-state-error">Explanation request failed: {latest.error.message}</p>}
      {latest.status === "success" && !record && <p className="science-state">No forecast is available to explain.</p>}
      {latest.status === "error" && record && <p className="science-state science-state-warning">Refresh failed; retaining the last successful explanation.</p>}

      {record && (
        <>
          <div className="science-summary-grid">
            <article className="science-card">
              <span className="science-card-label">PREDICTION BEING EXPLAINED</span>
              <strong className="science-primary-value">
                {record.availability === "unavailable" || record.probability === null
                  ? "Unavailable"
                  : percentage(record.probability)}
              </strong>
              <p>A new M1.0+ solar flare onset within 24 hours.</p>
              <dl className="science-details">
                <div><dt>Issued at</dt><dd>{formatUtc(record.issued_at_utc)}</dd></div>
                <div><dt>Input cutoff</dt><dd>{formatUtc(record.input_cutoff_utc)}</dd></div>
                <div><dt>Horizon end</dt><dd>{formatUtc(record.horizon_end_utc)}</dd></div>
              </dl>
            </article>
            <article className="science-card">
              <span className="science-card-label">MODEL / BASELINE IDENTIFICATION</span>
              <dl className="science-details">
                <div><dt>Forecast ID</dt><dd>{record.forecast_id}</dd></div>
                <div><dt>Run ID</dt><dd>{record.run_id}</dd></div>
                <div><dt>Bundle / artifact</dt><dd>{record.bundle_id ?? "Not provided"}</dd></div>
                <div><dt>Named baseline</dt><dd>{record.baseline?.method ?? "Not provided"}</dd></div>
                <div><dt>Calibration state</dt><dd>{record.calibration_state ?? "Not provided"}</dd></div>
              </dl>
            </article>
          </div>

          {!explanation ? (
            <p className="science-state science-state-warning">
              Explanation unavailable for this forecast. No feature contributions, base value or output value were supplied.
            </p>
          ) : (
            <>
              <article className="science-card science-explanation-card">
                <h2>Contribution summary</h2>
                <p className="science-explanation-copy">
                  Positive contributions increase the explained model output; negative contributions decrease it.
                  Values use the {explanation.scale === "log_odds" ? "log-odds" : "raw-margin"} scale.
                  They are not automatically percentage-point changes in event probability.
                </p>
                <dl className="science-scale-values">
                  <div><dt>Base value</dt><dd>{explanation.base_value}</dd></div>
                  <div><dt>Output value</dt><dd>{explanation.output_value}</dd></div>
                </dl>
                <div className="contribution-chart" role="img" aria-label="Signed feature contributions on the explained model scale">
                  {contributions.map((item) => (
                    <div className="contribution-row" key={item.feature_group}>
                      <span className="contribution-label">{item.feature_group}</span>
                      <span className="contribution-track" aria-hidden="true">
                        <span
                          className={`contribution-bar ${item.value >= 0 ? "is-positive" : "is-negative"}`}
                          style={{ width: `${Math.abs(item.value) / maxAbs * 100}%` }}
                        />
                      </span>
                      <strong>{item.value >= 0 ? "+" : ""}{item.value}</strong>
                    </div>
                  ))}
                </div>
                <table className="science-table">
                  <caption>Readable feature-contribution details</caption>
                  <thead><tr><th scope="col">Feature group</th><th scope="col">Direction</th><th scope="col">Scale contribution</th><th scope="col">Observed value</th></tr></thead>
                  <tbody>
                    {contributions.map((item) => (
                      <tr key={item.feature_group}>
                        <th scope="row">{item.feature_group}</th>
                        <td>{item.value > 0 ? "Positive" : item.value < 0 ? "Negative" : "Neutral"}</td>
                        <td>{item.value >= 0 ? "+" : ""}{item.value}</td>
                        <td>{item.display_value !== null && item.display_value !== undefined
                          ? `${item.display_value}${item.display_unit ? ` ${item.display_unit}` : ""}`
                          : "Not provided"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </article>
              <div className="contribution-directions">
                <article><h3>Positive factors ({positive.length})</h3><p>{positive.length ? positive.map((item) => item.feature_group).join(", ") : "No positive contributions supplied."}</p></article>
                <article><h3>Negative factors ({negative.length})</h3><p>{negative.length ? negative.map((item) => item.feature_group).join(", ") : "No negative contributions supplied."}</p></article>
              </div>
              <p className="science-caveat">Explanations describe model behavior. They do not establish physical causation or automatically translate to a calibrated probability change.</p>
            </>
          )}
        </>
      )}
    </section>
  );
}
