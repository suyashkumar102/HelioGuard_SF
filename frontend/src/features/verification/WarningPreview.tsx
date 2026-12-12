import { useCallback, useId, useState } from "react";
import type { HttpAdapter } from "../../api/http";
import type { WarningPreviewResponse } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";

const percent = (value: number | null) => value === null ? "—" : `${(100 * value).toFixed(1)}%`;
const utc = (value: string) => value.slice(0, 16).replace("T", " ") + " UTC";

export function WarningPreview({ adapter }: { adapter: HttpAdapter }) {
  const request = useCallback((signal: AbortSignal) => adapter.getWarningPreview(signal), [adapter]);
  const response = useAbortableRequest(request);
  if (response.status === "error") return <p className="science-state">Warning policy evidence is unavailable.</p>;
  const report = response.data?.report;
  return report ? <WarningStudy report={report} /> : null;
}

function WarningStudy({ report }: { report: NonNullable<WarningPreviewResponse["report"]> }) {
  const controlId = useId();
  const ids = Object.keys(report.scenarios);
  const [selected, setSelected] = useState(ids.includes("0.35/2/0/0") ? "0.35/2/0/0" : ids[0]);
  const [compare, setCompare] = useState(ids.includes("0.35/2/0/1") ? "0.35/2/0/1" : ids[0]);
  const policies = ids.map(id => {
    const [threshold, confirmation, cooldown, renewed] = id.split("/");
    return <option value={id} key={id}>{percent(Number(threshold))} threshold · {confirmation} confirmations · {cooldown} h cooldown · {renewed === "1" ? "renew" : "no renewal"}</option>;
  });
  return (
    <details className="science-card">
      <summary>Warning policy research preview · read-only</summary>
      <p>{report.policy_count} policies on four saved development folds. Results can overlap across folds. This preview does not execute policies; no notification policy is active.</p>
      <div className="verification-run-form">
        <label htmlFor={`${controlId}-policy`}>Policy</label>
        <select id={`${controlId}-policy`} value={selected} onChange={event => setSelected(event.target.value)}>{policies}</select>
        <label htmlFor={`${controlId}-compare`}>Compare with</label>
        <select id={`${controlId}-compare`} value={compare} onChange={event => setCompare(event.target.value)}>{policies}</select>
      </div>
      <div className="study-table-scroll">
        <table className="science-table">
          <thead><tr><th scope="col">Decision fold</th><th scope="col">Policy</th><th scope="col">Recall (hits / events)</th>
            <th scope="col">Precision</th><th scope="col">Misses</th><th scope="col">False episodes</th>
            <th scope="col">Unresolved</th><th scope="col">Warning hours</th><th scope="col">Median lead</th></tr></thead>
          <tbody>{[selected, compare].flatMap((id, index) => Object.entries(report.scenarios[id] ?? {}).map(([fold, row]) => (
            <tr key={`${index}:${fold}`}><th scope="row">{fold}</th><td>{index ? "Comparison" : "Selected"}</td>
              <td>{row.hits} / {row.events}</td><td>{percent(row.episode_precision)}</td><td>{row.misses}</td>
              <td>{row.false_episodes}</td><td>{row.unresolved}</td><td>{row.warning_hours}</td>
              <td>{row.lead_minutes === null ? "—" : `${Math.round(row.lead_minutes)} min`}</td></tr>
          )))}</tbody>
        </table>
      </div>
      <p>December 27 regression case · observed onset {utc(report.december_expiry.onset_utc)}. A single case is insufficient for policy selection.</p>
      {Object.entries(report.december_expiry.renewal).map(([renewed, starts]) => (
        <p key={renewed}>{renewed === "true" ? "Renewal" : "Fixed expiry"} · {starts.length ? starts.map(row =>
          `${utc(row.confirmed_utc)} → ${utc(row.expires_utc)} (${row.covers_onset ? "covers" : "misses"} onset)`).join(" · ") : "no confirmed start"}</p>
      ))}
    </details>
  );
}
