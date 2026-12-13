import type { ResearchAdvisory, ResearchRisk } from "../api/types/contracts";
import "./researchRisk.css";

const names: Record<ResearchRisk["level"], string> = {
  low: "Low", moderate: "Moderate", elevated: "Elevated", high: "High",
  very_high: "Very high", unavailable: "Unavailable",
};

export const researchRiskName = (risk: ResearchRisk) => names[risk.level];
const percent = (p: number) => new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 2 }).format(p);
export const shortUtc = (stamp: string) => stamp.slice(0, 16).replace("T", " ") + " UTC";

export function ResearchRiskSummary({ risk, horizonEnd }: { risk: ResearchRisk; horizonEnd: string }) {
  const delta = risk.change_pp;
  return (
    <aside className="research-risk" aria-label="Research risk at issue" data-risk={risk.level}>
      <span>Research risk</span>
      <strong>{researchRiskName(risk)}</strong>
      {risk.lower !== null && risk.upper !== null && <span>{percent(risk.lower)}–{percent(risk.upper)} probability band</span>}
      <span className="trend">{delta !== null ? <>{risk.trend} · {delta > 0 ? "+" : ""}{delta.toFixed(1)} pp vs {percent(risk.previous_probability!)}</>
        : "Trend needs two adjacent comparable forecasts"}</span>
      {risk.largest_driver_change && <small>
        Largest change in the raw score came from {risk.largest_driver_change.feature_group.replaceAll("_", " ")}
        {" "}({risk.largest_driver_change.change > 0 ? "+" : ""}{risk.largest_driver_change.change.toFixed(3)} log odds).
      </small>}
      <small>Window ends {shortUtc(horizonEnd)}. Bands are configurable research thresholds.</small>
    </aside>
  );
}

export function ResearchAdvisories({ items, unavailable }: { items: ResearchAdvisory[]; unavailable: boolean }) {
  const active = items.filter(item => item.status === "active");
  const history = items.filter(item => item.status !== "active");
  const render = (item: ResearchAdvisory) => (
    <li key={item.event_key}>
      <details>
        <summary><strong>{item.title}</strong> <span>{item.severity} · {item.status}</span></summary>
        <p>{item.reason}</p>
        <p>Recorded {shortUtc(item.issued_at_utc)} · {item.probability == null ? "No probability issued" : percent(item.probability)} · {names[item.risk_level]} research risk.</p>
        <p>Forecast window {shortUtc(item.forecast_start_utc)} to {shortUtc(item.forecast_end_utc)}.</p>
        {item.resolved_at_utc && <p>{item.status === "verified" ? "Verified" : "Resolved"} {shortUtc(item.resolved_at_utc)}.</p>}
        <p className="research-evidence-id">Issue {item.forecast_id} · input quality {item.observation_quality ?? "unknown"}{item.snapshot_id && <> · {item.snapshot_id}</>}</p>
      </details>
    </li>
  );
  return (
    <section className="research-journal" aria-labelledby="research-journal-title">
      <h2 id="research-journal-title">Research advisories</h2>

      {unavailable ? <p role="status">The advisory journal is unavailable.</p> :
        <p>{active.length ? `${active.length} active` : "No active research advisories"}</p>}
      {active.length > 0 && <ul>{active.map(render)}</ul>}
      {history.length > 0 && <details><summary>Advisory history ({history.length})</summary><ul>{history.map(render)}</ul></details>}
      <details><summary>Research rules and uses</summary>
        <p>Use this record to review changing flare conditions or gaps in the data. Official warnings are issued separately.</p>
        <p>Two adjacent forecasts at or above the elevated cutoff confirm sustained risk. Each advisory type has a six-hour cooldown. New issues and expiry close research alerts.</p>
        <p>Researchers can compare warning policies and investigate data gaps. HF radio and satellite teams can use the timestamps to align their own monitoring records. The forecast target is flare onset.</p>
      </details>
    </section>
  );
}
