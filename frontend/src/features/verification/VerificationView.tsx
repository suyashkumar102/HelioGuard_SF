import { useMemo, useState, type FormEvent } from "react";
import type { ApiAdapter } from "../../api/adapter";
import type { Verification } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";
import { ComparisonTable, ResearchEvidence } from "./ResearchEvidence";
import { WarningPreview } from "./WarningPreview";

interface VerificationViewProps {
  adapter: ApiAdapter;
}

function formatMetric(value: number | null | undefined): string {
  return value === null || value === undefined ? "Unavailable" : String(value);
}

function requestVerification(adapter: ApiAdapter, runId: string, signal: AbortSignal) {
  return adapter.mode === "http" ? adapter.getVerification(runId, signal) : adapter.getVerification(runId);
}

export default function VerificationView({ adapter }: VerificationViewProps) {
  const fixtureRunId = "fixture-evidence-run";
  const [httpRunId, setHttpRunId] = useState(() => new URLSearchParams(window.location.search).get("run")?.trim()
    ?? (window.location.pathname === "/verification" ? "goes18-research-4e5f108087050724" : ""));
  const [submittedRunId, setSubmittedRunId] = useState(httpRunId);
  const runId = adapter.mode === "fixture" ? fixtureRunId : submittedRunId;
  const request = useMemo(
    () => (signal: AbortSignal) => requestVerification(adapter, runId, signal),
    [adapter, runId],
  );
  const result = useAbortableRequest<Verification>(request, [runId], { execute: adapter.mode === "fixture" || Boolean(runId) });
  const received = result.data?.verification;
  const verification = received?.run_id === runId ? received : null;
  const bins = verification?.reliability_bins ?? [];

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const selected = httpRunId.trim();
    if (selected === runId) void result.run();
    else if (selected) setSubmittedRunId(selected);
  };

  return (
    <section className="science-view verification-view" aria-label="Forecast verification and model performance">
      {verification?.study && <ResearchEvidence view={verification} />}
      {adapter.mode === "http" && <WarningPreview adapter={adapter} />}
      {!verification?.study && (
      <header className="science-view-header">
        <div>
          <span className="science-kicker">HISTORICAL VERIFICATION · NOT CURRENT LIVE FORECAST</span>
          <p>Evidence reported by the server for the selected versioned run.</p>
        </div>
        {adapter.mode === "fixture" && <span className="science-fixture-tag">SYNTHETIC FIXTURE</span>}
      </header>
      )}

      {adapter.mode === "http" && (
        <form className="verification-run-form" onSubmit={submit}>
          <label htmlFor="verification-run-id">Known verification run ID</label>
          <div>
            <input id="verification-run-id" value={httpRunId} onChange={(event) => setHttpRunId(event.target.value)} placeholder="Enter a documented run ID" />
            <button type="submit" disabled={!httpRunId.trim()}>Load verification</button>
          </div>
        </form>
      )}

      {adapter.mode === "http" && !submittedRunId && <p className="science-state">Enter a known run ID to request verification evidence.</p>}
      {result.status === "loading" && <p className="science-state">Loading verification evidence…</p>}
      {result.status === "error" && <p className="science-state science-state-error">Verification request failed: {result.error.message}</p>}
      {result.status === "success" && verification?.claim_state === "pending" && <p className="science-state science-state-warning">Verification evidence is pending.</p>}

      {verification && (
        <>
          <div className="verification-provenance">
            <span>Run: {verification.run_id}</span>
            <span>Split: {verification.split_id}</span>
            <span>Claim: {verification.claim_state === "development" ? "Development evidence" : verification.claim_state === "frozen_test" ? "Frozen held-out test" : "Pending"}</span>
          </div>
          {verification.claim_state === "development" && !verification.study && (
            <p className="science-caveat">Development evidence only. It must not be interpreted as frozen held-out test performance.</p>
          )}

          <div className="science-summary-grid">
            <article className="science-card">
              <span className="science-card-label">SAMPLE SUPPORT</span>
              <dl className="science-details">
                <div><dt>Eligible</dt><dd>{formatMetric(verification.eligible_count)}</dd></div>
                <div><dt>Issued</dt><dd>{formatMetric(verification.issued_count)}</dd></div>
                <div><dt>Verified</dt><dd>{formatMetric(verification.verified_count)}</dd></div>
                <div><dt>Positive outcomes</dt><dd>{formatMetric(verification.positive_count)}</dd></div>
              </dl>
            </article>
            <article className="science-card">
              <span className="science-card-label">REFERENCE AND RELIABILITY</span>
              <dl className="science-details">
                <div><dt>Reference method</dt><dd>{verification.reference_method ?? "Unavailable"}</dd></div>
                <div><dt>Reliability method</dt><dd>{verification.reliability_method ?? "Unavailable"}</dd></div>
                <div><dt>Target</dt><dd>{verification.target_id}</dd></div>
              </dl>
            </article>
          </div>

          <article className="science-card">
            <h2>Method performance</h2>
            {verification.study ? <ComparisonTable view={verification} /> : Object.keys(verification.methods).length === 0 ? (
              <p className="science-muted">No methods or scores were supplied.</p>
            ) : (
              <div className="method-grid">
                {Object.entries(verification.methods).map(([name, method]) => (
                  <article className="method-card" key={name}>
                    <h3>{name}</h3>
                    <p>Scoring support: {method.support_count}</p>
                    <dl>
                      <div><dt>Brier score</dt><dd>{formatMetric(method.brier_score)}</dd></div>
                      <div><dt>Brier skill vs reference</dt><dd>{formatMetric(method.brier_skill_vs_reference)}</dd></div>
                      <div><dt>Log loss</dt><dd>{formatMetric(method.log_loss)}</dd></div>
                      <div><dt>Average precision</dt><dd>{formatMetric(method.average_precision)}</dd></div>
                      <div><dt>TSS</dt><dd>{formatMetric(method.true_skill_statistic)}</dd></div>
                      <div><dt>Precision</dt><dd>{formatMetric(method.precision)}</dd></div>
                      <div><dt>Recall</dt><dd>{formatMetric(method.recall)}</dd></div>
                      <div><dt>False-positive rate</dt><dd>{formatMetric(method.false_positive_rate)}</dd></div>
                      <div><dt>False-alarm ratio</dt><dd>{formatMetric(method.false_alarm_ratio)}</dd></div>
                    </dl>
                  </article>
                ))}
              </div>
            )}
          </article>

          <article className="science-card">
            <h2>Reliability bins</h2>
            {bins.length === 0 ? (
              <p className="science-muted">No reliability bins were supplied.</p>
            ) : (
              <div className="study-table-scroll"><table className="science-table reliability-table">
                <caption>Mean forecast probability and observed frequency across historical groups</caption>
                <thead><tr><th scope="col">Probability bin</th><th scope="col">Support</th><th scope="col">Mean probability</th><th scope="col">Observed rate</th>{verification.study && <><th scope="col">UTC weeks</th><th scope="col">95% interval</th></>}</tr></thead>
                <tbody>
                  {bins.map((bin, index) => (
                    <tr key={`${bin.lower}-${bin.upper}-${index}`}>
                      <th scope="row">{bin.lower} to {bin.upper}</th>
                      <td>{bin.n}{bin.n === 0 ? " · empty" : ""}</td>
                      <td>{verification.study ? bin.mean_probability?.toFixed(3) ?? "—" : bin.mean_probability ?? "Unavailable"}</td>
                      <td>{verification.study ? bin.observed_rate?.toFixed(3) ?? "—" : bin.observed_rate ?? "Unavailable"}</td>
                      {verification.study && <><td>{bin.week_count ?? "—"}</td><td>{bin.observed_rate_interval?.map((value) => value.toFixed(3)).join("–") ?? "Insufficient support"}</td></>}
                    </tr>
                  ))}
                </tbody>
              </table></div>
            )}
          </article>

          {verification.paired_intervals?.length ? (
            <article className="science-card">
              <h2>Paired uncertainty</h2>
              <div className="paired-list">
                {verification.paired_intervals.filter((item) => !verification.study || item.resampling_id.includes("-168h-")).map((interval) => (
                  <div key={`${interval.metric}-${interval.reference_method}-${interval.resampling_id}`}>
                    <strong>{interval.metric.replaceAll("_", " ")}</strong>
                    <span>{interval.method} vs {interval.reference_method}</span>
                    <span>Estimate {verification.study ? interval.estimate.toFixed(4) : interval.estimate} · {interval.confidence_level * 100}% interval [{verification.study ? interval.lower.toFixed(4) : interval.lower}, {verification.study ? interval.upper.toFixed(4) : interval.upper}]</span>
                    <span>Resampling: {interval.resampling_id}</span>
                  </div>
                ))}
              </div>
            </article>
          ) : <p className="science-muted">Paired uncertainty intervals are unavailable.</p>}

          {verification.quiet_summary ? (
            <article className="science-card">
              <h2>Quiet-event evidence</h2>
              {verification.study && <p className="science-muted">Eligibility requires {verification.study.quiet_proxy_hours} hours of complete XRS-B history below M1.0. First reported onsets are checked separately. Limited event support makes this analysis exploratory.</p>}
              <p className="science-caveat">
                These counts cover reachable first onsets in the scored cohort. Unreachable and censored first-onset totals are not provided by this v0 response.
              </p>
              <dl className="science-details">
                <div><dt>Eligible issues</dt><dd>{verification.quiet_summary.eligible_issue_count}</dd></div>
                <div><dt>Reachable first onsets</dt><dd>{verification.quiet_summary.distinct_onsets}</dd></div>
                <div><dt>Detected onsets</dt><dd>{verification.quiet_summary.detected_onsets}</dd></div>
                <div><dt>Missed onsets</dt><dd>{verification.quiet_summary.missed_onsets}</dd></div>
                <div><dt>Warning episodes</dt><dd>{verification.quiet_summary.warning_count}</dd></div>
                <div><dt>False warning episodes</dt><dd>{verification.quiet_summary.false_warning_count}</dd></div>
                <div><dt>Covered quiet days</dt><dd>{verification.quiet_summary.covered_quiet_days}</dd></div>
                <div><dt>Median lead</dt><dd>{verification.quiet_summary.median_lead_hours === null ? "Unavailable" : `${verification.quiet_summary.median_lead_hours} h`}</dd></div>
              </dl>
            </article>
          ) : <p className="science-muted">Quiet-event evidence is unavailable.</p>}
        </>
      )}
    </section>
  );
}
