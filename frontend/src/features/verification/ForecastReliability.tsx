import { useCallback, useState } from "react";
import type { HttpAdapter } from "../../api/http";
import type { ForecastRecord, Verification } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";
import "../forecastEvidence.css";

export const STUDY_RUN = "goes18-research-4e5f108087050724";
const studyBundle = STUDY_RUN + "-history_logit";
const target = "goes_m1_onset_24h";
const percent = (n: number) => (n * 100).toFixed(1) + "%";
type Audit = Verification["verification"];

function matchesStudy(record: ForecastRecord) {
  if (record.calibration_state !== "validated" || record.target_id !== target) return false;
  if (record.mode === "hindcast") return record.run_id === STUDY_RUN && record.bundle_id === studyBundle;
  const digest = record.experimental_compatibility_sha256;
  return record.mode === "live" && !!digest && record.applicability?.scope === "experimental_live"
    && record.bundle_id === studyBundle + "-swpc-" + digest.slice(0, 12);
}

function reliabilityBin(audit: Audit, p: number) {
  if (audit.run_id !== STUDY_RUN || audit.target_id !== target || audit.claim_state !== "development"
    || audit.study?.model !== "history_logit" || audit.study.calibration !== "sigmoid"
    || audit.reliability_method !== "selected") return;
  return audit.reliability_bins.find(bin => bin.lower <= p && (p < bin.upper || (p === 1 && bin.upper === 1)));
}

function ReliabilityEvidence({ adapter, probability, live }: {
  adapter: HttpAdapter; probability: number; live: boolean;
}) {
  const [opened, setOpened] = useState(false);
  const request = useCallback((signal: AbortSignal) => adapter.getVerification(STUDY_RUN, signal), [adapter]);
  const state = useAbortableRequest(request, [], { execute: opened });
  const bin = state.data ? reliabilityBin(state.data.verification, probability) : undefined;
  const interval = bin?.observed_rate_interval;
  return (
    <details className="forecast-evidence reliability-evidence" onToggle={event => setOpened(event.currentTarget.open)}>
      <summary>See how similar probabilities performed</summary>
      {state.status === "loading" && <p role="status">Loading historical evidence…</p>}
      {state.status === "error" && <p role="status">Historical evidence is temporarily unavailable.</p>}
      {state.status === "success" && (bin && bin.n > 0 && bin.mean_probability !== null && bin.observed_rate !== null ? (
        <>
          <p>Historical forecasts from {percent(bin.lower)} to {percent(bin.upper)} across <strong>{bin.n.toLocaleString()}</strong> hourly issues{bin.week_count != null && <> in {bin.week_count} UTC weeks</>}.</p>
          <dl className="evidence-comparison">
            <div><dt>Average forecast</dt><dd>{percent(bin.mean_probability)}</dd></div>
            <div><dt>Flare followed</dt><dd>{percent(bin.observed_rate)}</dd></div>
          </dl>
          {interval && <p>Historical frequency interval (95%) <strong>{percent(interval[0])}–{percent(interval[1])}</strong>.</p>}
          <p className="evidence-note">{live
            ? "This is a retrospective comparison for the parent model. Live reliability is still being measured."
            : "Forecast windows overlap. The interval describes the historical group’s event frequency."}</p>
        </>
      ) : <p>No verified historical comparison is available in this probability range.</p>)}
      <a href="/verification">Open the full study →</a>
    </details>
  );
}

export default function ForecastReliability({ record, probability, adapter }: {
  record: ForecastRecord; probability: number; adapter: HttpAdapter;
}) {
  if (!matchesStudy(record)) return null;
  return <ReliabilityEvidence adapter={adapter} probability={probability} live={record.mode === "live"} />;
}
