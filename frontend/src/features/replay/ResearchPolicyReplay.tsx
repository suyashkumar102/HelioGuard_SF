import { useCallback, useState } from "react";
import type { HttpAdapter } from "../../api/http";
import type { CasePolicy, ForecastCase, PolicyLane } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";
import { shortUtc } from "../ResearchRisk";

const hours = 3_600_000;
const cuts = [20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70];
const names = { fixed: "Fixed 24 hours", renew: "Renew after expiry" };

function Lane({ name, lane, study, onset }: {
  name: string; lane: PolicyLane; study: CasePolicy; onset?: string;
}) {
  const start = Date.parse(study.lookback_start_utc);
  const issue = Date.parse(study.issue_at_utc);
  const duration = issue + 24 * hours - start;
  const position = (stamp: string) => (Date.parse(stamp) - start) / duration * 100;
  const active = lane.active_at_issue;
  const covered = onset && active && Date.parse(onset) > Date.parse(active.start_utc)
    && Date.parse(onset) <= Date.parse(active.end_utc);
  return (
    <div className="research-policy-lane">
      <h3>{name}</h3>
      <div className="policy-track" aria-hidden="true">
        {lane.episodes.map(episode => (
          <span key={episode.episode_id} className="policy-window" style={{
            left: position(episode.start_utc) + "%",
            width: Math.max(0, position(episode.end_utc) - position(episode.start_utc)) + "%",
          }} />
        ))}
        <span className="policy-issue" style={{ left: position(study.issue_at_utc) + "%" }} />
        {onset && <span className="policy-onset" style={{ left: position(onset) + "%" }} />}
      </div>
      <p>{lane.episodes.length} advisory windows · {lane.covered_hours} saved hourly issues covered before or at issue.</p>
      <p>{active ? <>Active at issue. Expires {shortUtc(active.end_utc)}.</> : "No active window at issue."}</p>
      {onset && <p className="policy-result"><strong>{covered ? "Covered the verified onset" : "Did not cover the verified onset"}</strong>
        {covered && active && <> · {((Date.parse(onset) - Date.parse(active.start_utc)) / hours).toFixed(1)} hours from start to onset</>}</p>}
    </div>
  );
}

export default function ResearchPolicyReplay({ data, adapter, result }: {
  data: ForecastCase; adapter: HttpAdapter; result: ForecastCase["result"];
}) {
  const [opened, setOpened] = useState(false);
  const [cut, setCut] = useState(35);
  const [confirmation, setConfirmation] = useState(2);
  const [cooldown, setCooldown] = useState(6);
  const request = useCallback((signal: AbortSignal) => adapter.getCasePolicy?.(data.slug, cut / 100, confirmation, cooldown, signal)
    ?? Promise.reject(new Error("Research policy replay is unavailable")), [adapter, data.slug, cut, confirmation, cooldown]);
  const state = useAbortableRequest(request, [], { execute: opened && Boolean(adapter.getCasePolicy) });
  const study = state.status === "success" && state.data.forecast_id === data.forecast.forecast_id ? state.data : null;
  if (!adapter.getCasePolicy) return null;
  return (
    <details className="research-journal research-policy" onToggle={e => setOpened(e.currentTarget.open)}>
      <summary>Compare advisory policies</summary>
      <p>Run two policies over the saved forecasts available by issue time. Reveal the verified outcome to check whether each window covered the onset.</p>
      <fieldset className="research-policy-controls">
        <legend>Research settings</legend>
        <label>Trigger probability <select aria-label="Trigger probability" value={cut} onChange={e => setCut(Number(e.target.value))}>
          {cuts.map(n => <option key={n} value={n}>{n}%</option>)}
        </select></label>
        <label>Consecutive issues <select aria-label="Consecutive issues" value={confirmation} onChange={e => setConfirmation(Number(e.target.value))}>
          {[1, 2, 3].map(n => <option key={n}>{n}</option>)}
        </select></label>
        <label>Cooldown <select aria-label="Cooldown" value={cooldown} onChange={e => setCooldown(Number(e.target.value))}>
          {[0, 6, 12, 24].map(n => <option key={n} value={n}>{n} h</option>)}
        </select></label>
      </fieldset>
      {(state.status === "idle" || state.status === "loading") && <p role="status">Simulating the saved forecast sequence…</p>}
      {state.status === "error" && <p role="status">The historical policy simulation is unavailable.</p>}
      {study && <>
        <p>{study.scored_hours} calibrated scores from {study.issued_hours} saved attempts across seven days. Gaps interrupt confirmation.</p>
        <div className="policy-legend">
          <span>Amber · advisory window</span><span>White · case issue</span>{result && <span>Blue · verified onset</span>}
        </div>
        {(["fixed", "renew"] as const).map(key => <Lane key={key} name={names[key]} lane={study.lanes[key]}
          study={study} onset={result?.event.onset_at_utc} />)}
        <p className="evidence-note">The simulation stops updating at the case issue. Any window extending beyond that point is carried forward to its expiry. These are research scenarios for comparing coverage and time under advisory.</p>
      </>}
    </details>
  );
}
