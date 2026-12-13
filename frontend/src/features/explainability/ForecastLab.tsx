import { useCallback, useState } from "react";
import type { HttpAdapter } from "../../api/http";
import type { ForecastLab as LabResponse, ForecastRecord, LabDetail, LabFeature } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";
import { ResearchAdvisories, researchRiskName } from "../ResearchRisk";
import "./forecastLab.css";

const percent = (n: number) => (n * 100).toFixed(2).replace(/0$/, "").replace(/\.0$/, "") + "%";
const signed = (n: number, decimals = 3) => (n > 0 ? "+" : "") + n.toFixed(decimals);
const utc = (s: string) => s.slice(0, 16).replace("T", " ") + " UTC";
const feedValue = (feature: LabFeature, value = feature.value) =>
  feature.unit === "count" ? String(value) : (10 ** value).toExponential(2) + " W/m²";
const hours = (minutes: number) => minutes >= 60 ? minutes / 60 + " hours" : minutes + " minutes";

const driverNames: Record<string, string> = {
  median_6h: "Typical X-ray levels over six hours",
  floor_24h: "Background X-rays over the past day",
  floor_72h: "Background X-rays over three days",
  peak_1h: "The highest X-ray reading in the past hour",
  peak_6h: "The highest X-ray reading in six hours",
  peak_24h: "The highest X-ray reading in the past day",
  peak_72h: "The highest X-ray reading in three days",
  m_episodes_24h: "Bursts of strong X-rays over the past day",
  m_episodes_72h: "Bursts of strong X-rays over three days",
};

const driverName = (feature: LabFeature) => driverNames[feature.name] ?? feature.label;

function chances(probability: number) {
  if (probability === 0 || probability === 1) return null;
  if (probability < .01) return "Less than 1 chance in 100";
  if (probability > .99) return "More than 99 chances in 100";
  const total = probability < .1 || probability >= .95 ? 100 : 10;
  const count = Math.round(total * probability);
  return "About " + count + (count === 1 ? " chance" : " chances") + " in " + total;
}

function qualityText(record: ForecastRecord, detail: LabDetail | null) {
  if (record.probability == null) {
    switch (record.reason) {
      case "stale_observations": return "The latest satellite readings were too old to use.";
      case "feed_unavailable": return "The satellite data feed could not be reached.";
      case "invalid_payload": return "The satellite readings could not be checked.";
      case "unsupported_source": return "The satellite source was not approved for this forecast.";
      default: return "The data or conditions did not meet the checks for issuing a forecast.";
    }
  }
  if (record.availability === "degraded" || record.quality?.state === "degraded") {
    if (detail?.input_channels.includes("XRS-B") && record.quality?.coverage_by_band.xrs_b === 1
        && (record.quality?.coverage_by_band.xrs_a ?? 1) < 1) {
      return "Some satellite readings were missing. The main X-ray channel used for this estimate had readings near the time of the forecast.";
    }
    return "There were gaps in the satellite readings. Read the estimate with caution.";
  }
  return record.quality?.state === "normal"
    ? "The satellite readings passed the data checks."
    : "See Technical details for what we know about the satellite readings.";
}

function changeText(previous: number, current: number, example = false) {
  if (percent(previous) === percent(current)) {
    return "The chance " + (example ? "would stay" : "stayed") + " near " + percent(current) + ".";
  }
  const change = current > previous ? (example ? "would rise" : "rose") : (example ? "would fall" : "fell");
  return "The chance " + change + " from " + percent(previous) + " to " + percent(current) + ".";
}


export default function ForecastLab({ adapter }: { adapter: HttpAdapter }) {
  const [selected, setSelected] = useState<string | null>(null);
  const request = useCallback(async (signal: AbortSignal) => ({
    selection: selected,
    result: await adapter.getForecastLab!(selected, signal),
  }), [adapter, selected]);
  const state = useAbortableRequest(request);
  const cached = state.data?.result;
  const data = state.data?.selection === selected ? cached : null;
  const loading = state.status === "loading" || (!data && state.status !== "error");
  return <section className="forecast-lab" aria-label="Forecast explanation">
    <div className="lab-toolbar">
      <label>Saved forecast
        <select value={selected ?? ""} onChange={e => setSelected(e.target.value || null)}>
          <option value="">Latest live forecast</option>
          {cached?.choices.map(item => <option key={item.forecast_id} value={item.forecast_id}>
            {utc(item.issued_at_utc)} · {item.probability == null ? "No forecast" : percent(item.probability)}
          </option>)}
        </select>
      </label>
      <button type="button" onClick={() => void state.run()} disabled={loading}>Check for updates</button>
    </div>
    {loading && <p role="status">Loading the selected forecast…</p>}
    {state.status === "error" && <p role="alert">We could not load the forecast.{data && " Showing the forecast we last received."}</p>}
    {data?.forecast ? <IssuePanel key={data.forecast.forecast_id} record={data.forecast} data={data} />
      : !loading && state.status === "success" && <div className="lab-section"><h2>No saved live forecast</h2>
        <p>You can still see how a past forecast worked using real solar observations.</p><a href="/replay">Try a historical replay</a></div>}
  </section>;
}

function IssuePanel({ record, data }: { record: ForecastRecord; data: LabResponse }) {
  const detail = data.detail;
  const ranked = [...(detail?.features ?? [])].sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));
  const strongest = ranked[0];
  const [chosen, select] = useState(strongest?.name ?? "");
  const [scenarioId, setScenario] = useState("");
  const feature = detail?.features.find(item => item.name === chosen) ?? strongest;
  const scenario = detail?.scenarios.find(item => item.id === scenarioId);
  const alternative = scenario?.features.find(item => item.name === feature?.name);
  const outside = detail?.features.filter(item => item.outside_reference) ?? [];
  const baseline = record.baseline;
  const relative = record.probability != null && baseline ? record.probability - baseline.probability : null;
  const everydayChance = record.probability == null ? null : chances(record.probability);
  const past = Date.parse(record.horizon_end_utc) <= Date.now();
  return <>
    <div className="lab-composition">
      <section className="lab-brief" aria-label="Forecast at a glance">
        <div>
          <p className="lab-kicker">{past ? "Past forecast" : "Live forecast"} · {utc(record.issued_at_utc)}</p>

          <strong className="lab-probability">{record.probability == null ? "No forecast" : percent(record.probability)}</strong>
          {record.probability != null && <>
            <p className="lab-event">{past ? "Chance of a new strong solar flare during that 24-hour period."
              : "Chance of a new strong solar flare in the next 24 hours."}</p>
            {everydayChance && <p>{everydayChance}</p>}
          </>}
          <p className="input-note">{qualityText(record, detail)}</p>
          {data.unavailable_reason && <p>{data.unavailable_reason}</p>}
          {!!detail?.scenarios.length && <a className="jump-dna" href="#forecast-dna">Try a past day</a>}
        </div>
        <div className="lab-interpretation">
          {record.probability != null && <section>
            <h2>Strongest drivers</h2>
            {strongest && <div className="driver-rank">
              <p>Effect on the model score in log odds, before calibration</p>
              {ranked.slice(0, 4).map(item => {
                const score = item.contribution;
                const size = 50 * Math.abs(score) / (Math.abs(strongest.contribution) || 1);
                return <button key={item.name} type="button" aria-pressed={item.name === chosen}
                  onClick={() => select(item.name)}>
                  <span>{item.label}</span>
                  <span className="driver-axis" aria-hidden="true">
                    <i className={score < 0 ? "lab-minus" : "lab-plus"}
                      style={{ width: size + "%", left: (score < 0 ? 50 - size : 50) + "%" }} />
                  </span>
                  <span>{signed(score)}</span>
                </button>;
              })}
              {feature && <p className="reading-note"><strong>{feature.label} · {feedValue(feature)}</strong> {feature.meaning}</p>}
            </div>}
            {strongest && strongest.contribution !== 0 && <p>{driverName(strongest)} pushed the estimate
              {" "}{strongest.contribution < 0 ? "down" : "up"} more than any other reading.</p>}
            {relative != null && baseline && <p>A simpler estimate {baseline.method === "xrs_persistence" && "based on recent solar activity "}gave {percent(baseline.probability)}.
              {" "}{Math.abs(relative) < .00005 ? "The two estimates were about the same." :
              relative < 0 ? "HelioGuard gave a lower chance." : "HelioGuard gave a higher chance."}</p>}
            {!strongest && <p>The readings behind this saved forecast could not be checked here.</p>}
          </section>}
          <section>
            {record.probability != null && <>
              {outside.length > 0 && <p>Some readings were outside the range the model usually saw when it learned from past data.</p>}
              <p>{detail && "The model is designed for periods when the Sun has been quiet. "}We are still checking how well it works on new events.</p>
            </>}
          </section>
        </div>
      </section>

      {detail && feature && <section className="lab-section" tabIndex={-1} id="forecast-dna" aria-labelledby="dna-title">
        <header className="lab-section-header"><h2 id="dna-title">Forecast DNA</h2>
          <p>What if the Sun looked different? Compare this issue with the same model using an earlier day’s satellite readings.</p></header>
        <DNA detail={detail} currentRisk={data.risk} scenarioId={scenarioId} setScenario={setScenario} selectedFeature={feature} selectFeature={select} />
      </section>}
    </div>
    {detail && feature && <section className="lab-section" aria-labelledby="change-title">
        <h2 id="change-title">Did the forecast change?</h2>
        <p>{detail.evolution ? changeText(detail.evolution.probability, detail.probability) :
          "We need two forecasts from consecutive hours using the same model to compare them."}</p>
      </section>}

    <details className="lab-details">
      <summary>Technical details</summary>
      {detail && feature && <>
        <section className="lab-section" aria-labelledby="waterfall-title">
          <header className="lab-section-header"><h2 id="waterfall-title">How each reading changed the estimate</h2>
            <p>Select a bar to see the reading and compare it with past readings.</p></header>
          <div className="lab-waterfall-layout">
            <Waterfall detail={detail} selected={feature.name} onSelect={select} />
            <FeatureContext feature={feature} alternative={alternative} />
          </div>
          <div className="lab-calibration" aria-label="Calibration path">
            <div><small>Raw score</small><strong>{signed(detail.raw_score)}</strong></div>
            <span aria-hidden="true">→</span>
            <div><small>Before historical calibration</small><strong>{percent(detail.uncalibrated_probability)}</strong></div>
            <span aria-hidden="true">→</span>
            <div><small>Issued probability</small><strong>{percent(detail.probability)}</strong></div>
          </div>
        </section>
        {detail.evolution && <Evolution detail={detail} record={record} risk={data.risk} />}
      </>}
      <ResearchAdvisories items={data.advisories} unavailable={false} />
      <h2>Forecast record</h2>
      <dl>
        <div><dt>Forecast and run</dt><dd>{record.forecast_id} · {record.run_id}</dd></div>
        <div><dt>Observation cutoff</dt><dd>{record.input_cutoff_utc}</dd></div>
        {record.reason && <div><dt>Recorded reason</dt><dd>{record.reason}</dd></div>}
        {data.unavailable_reason && <div><dt>Model evidence</dt><dd>{data.unavailable_reason}</dd></div>}
        {data.risk && <div><dt>Research risk category</dt><dd>{researchRiskName(data.risk)}
          {data.risk.lower != null && data.risk.upper != null && <> · {percent(data.risk.lower)}–{percent(data.risk.upper)}</>}</dd></div>}
        <div><dt>Validity ends</dt><dd>{record.horizon_end_utc}</dd></div>
        <div><dt>Bundle</dt><dd>{record.bundle_id ?? "Unavailable"}</dd></div>
        <div><dt>Input quality</dt><dd>{record.quality?.state ?? "Unavailable"}{record.quality?.coverage_by_band.xrs_b != null &&
          <> · XRS-B near issue {percent(record.quality.coverage_by_band.xrs_b)}</>}</dd></div>
        {detail && <>
          <div><dt>Snapshot identity</dt><dd>{detail.snapshot_id}</dd></div>
          <div><dt>Manifest and live transfer SHA-256</dt><dd>{detail.manifest_sha256}<br />{detail.compatibility_sha256}</dd></div>
          <div><dt>Calibration</dt><dd>Sigmoid of ({detail.calibration_slope} × raw score {signed(detail.calibration_intercept, 6)})</dd></div>
          <div><dt>Issued probability reconstruction error</dt><dd>{detail.probability_parity_error.toExponential(2)}</dd></div>
          <div><dt>Feature attribution method</dt><dd>Fitted coefficient multiplied by the saved standardized input, in log odds.</dd></div>
        </>}
      </dl>
    </details>
  </>;
}

function Waterfall({ detail, selected, onSelect }: { detail: LabDetail; selected: string; onSelect: (name: string) => void }) {
  const [grouped, setGrouped] = useState(false);
  const parts = grouped
    ? detail.groups.map(item => ({ label: item.feature_group, value: item.value,
      feature: detail.features.find(f => f.group === item.feature_group)?.name }))
    : detail.features.map(item => ({ label: item.label, value: item.contribution, feature: item.name }));
  let subtotal = detail.starting_score;
  const steps = [{ label: "Starting score", value: subtotal, from: 0, to: subtotal, feature: undefined },
    ...parts.map(part => {
      const from = subtotal;
      subtotal += part.value;
      return { ...part, from, to: subtotal };
    }),
    { label: "Final raw score", value: detail.raw_score, from: 0, to: detail.raw_score, feature: undefined }];
  const values = steps.flatMap(stage => [stage.from, stage.to]);
  const low = Math.min(0, ...values) - .12;
  const span = Math.max(0, ...values) + .12 - low;
  const position = (n: number) => (n - low) / span * 100 + "%";
  return <div>
    <div className="lab-view-controls" role="group" aria-label="Waterfall grouping">
      <button type="button" aria-pressed={!grouped} onClick={() => setGrouped(false)}>Individual features</button>
      <button type="button" aria-pressed={grouped} onClick={() => setGrouped(true)}>Grouped</button>
    </div>
    <p className="lab-chart-note">Cumulative model score · log odds</p>
    <div className="lab-waterfall" aria-label="Prediction waterfall">
      {steps.map((step, i) => {
        const graph = <><span>{step.label}</span>
          <span className="lab-waterfall-track" aria-hidden="true">
            <i className="lab-zero" style={{ left: position(0) }} />
            <i className={!step.feature ? "lab-total" : step.value < 0 ? "lab-minus" : step.value > 0 ? "lab-plus" : "lab-neutral"}
              style={{ left: position(Math.min(step.from, step.to)), width: Math.abs(step.value) / span * 100 + "%" }} />
            {i < steps.length - 2 && <i className="lab-connector" style={{ left: position(step.to) }} />}
          </span><code>{signed(step.value)}</code></>;
        return step.feature
          ? <button type="button" className="lab-waterfall-row" aria-pressed={selected === step.feature}
            key={step.label} onClick={() => onSelect(step.feature!)}>{graph}</button>
          : <div className="lab-waterfall-row" key={step.label}>{graph}</div>;
      })}
    </div>
  </div>;
}

function FeatureContext({ feature, alternative }: { feature: LabFeature; alternative?: LabFeature }) {
  const low = Math.min(feature.value, feature.reference_low, alternative?.value ?? feature.value);
  const high = Math.max(feature.value, feature.reference_high, alternative?.value ?? feature.value);
  const position = (n: number) => (high === low ? 50 : 5 + 90 * (n - low) / (high - low)) + "%";
  return <aside className="lab-context" aria-label="Selected feature">
    <p className="lab-kicker">{feature.group} · {hours(feature.window_minutes)}</p>
    <h3>{feature.label}</h3><p>{feature.meaning}</p>
    <dl>
      <div><dt>Issued observation</dt><dd>{feedValue(feature)}</dd></div>
      <div><dt>Signed score contribution</dt><dd>{signed(feature.contribution)} log odds</dd></div>
    </dl>
    <p className={feature.outside_reference ? "lab-unusual" : ""}>
      {feature.outside_reference ? "Outside" : "Inside"} the central fitting range.
    </p>
    <div className="lab-range" aria-hidden="true">
      <span style={{ left: position(feature.reference_low), right: "calc(100% - " + position(feature.reference_high) + ")" }} />
      <i style={{ left: position(feature.value) }} />
      {alternative && <i className="lab-alternative" style={{ left: position(alternative.value) }} />}
    </div>
    <p className="lab-chart-note">Fitting percentiles 1–99 · {feedValue(feature, feature.reference_low)} to {feedValue(feature, feature.reference_high)}.</p>
    {alternative && <p>Archive value {feedValue(alternative)}.</p>}
  </aside>;
}

function DNA({ detail, currentRisk, scenarioId, setScenario, selectedFeature, selectFeature }: {
  detail: LabDetail; currentRisk: LabResponse["risk"]; scenarioId: string; setScenario: (id: string) => void;
  selectedFeature: LabFeature; selectFeature: (name: string) => void;
}) {
  const [grouped, setGrouped] = useState(false);
  const scenario = detail.scenarios.find(item => item.id === scenarioId);
  const visible = grouped ? detail.features.filter(item => item.group === selectedFeature.group) : [selectedFeature];
  if (!detail.scenarios.length) return <p>{detail.scenario_unavailable_reason ?? "There are no checked past days available for this forecast."}</p>;
  return <>
    <div className="lab-dna-controls">
      <label>Choose a past day
        <select value={scenarioId} onChange={e => setScenario(e.target.value)}>
          <option value="">Choose a day to compare</option>
          {detail.scenarios.map(item => <option key={item.id} value={item.id}>
            {item.observed_at_utc.slice(0, 10)}{item.label === "Lowest background" ? " · Weaker background X-rays" : item.label === "Highest background" ? " · Stronger background X-rays" : ""}
          </option>)}
        </select>
      </label>
      <button type="button" disabled={!scenario} onClick={() => setScenario("")}>Clear comparison</button>
    </div>
    <div className="dna-bridge" aria-live="polite" key={scenarioId}>
      <div>Actual forecast<strong>{percent(detail.probability)}</strong>
        {currentRisk && <small>{researchRiskName(currentRisk)} research risk</small>}
      </div>
      <svg viewBox="0 0 120 54" aria-hidden="true" preserveAspectRatio="none">
        {[-2, -1, 0, 1, 2].map(i => <path key={i} pathLength="1"
          d={`M0,27 C32,${27 + i * 24} 88,${27 - i * 24} 120,27`} fill="none"
          stroke={i < 0 ? "var(--sky)" : "var(--gold)"} strokeWidth="1.2" />)}
      </svg>
      <div>With earlier readings<strong>{scenario ? percent(scenario.probability) : "—"}</strong>
        {scenario && <small>{researchRiskName(scenario.risk)} research risk</small>}
      </div>
    </div>
    {scenario ? <>
      <p className="scenario-shift">{signed(scenario.change_pp, 2)} percentage points</p>
      <p>{changeText(detail.probability, scenario.probability, true)} This is a what-if example based on past readings.</p>
      {scenario.crosses_research_threshold && <p>This example crosses the {percent(detail.research_threshold)} level used to flag higher chances for research.</p>}
      <details className="lab-comparison-details">
        <summary>See the readings and research risk</summary>
        <p>Change in probability {signed(scenario.change_pp, 2)} percentage points. Research risk
          {" "}{currentRisk ? researchRiskName(currentRisk) + " → " : ""}{researchRiskName(scenario.risk)}.
          {" "}{scenario.crosses_research_threshold ? "Crosses" : "Stays on the same side of"} the {percent(detail.research_threshold)} research threshold.</p>
        <label>Readings to compare
          <select value={grouped ? "group:" + selectedFeature.group : selectedFeature.name} onChange={e => {
            const value = e.target.value;
            setGrouped(value.startsWith("group:"));
            selectFeature(value.startsWith("group:") ? detail.features.find(item => item.group === value.slice(6))!.name : value);
          }}>
            {detail.features.map(item => <option key={item.name} value={item.name}>{driverName(item)}</option>)}
            {detail.groups.map(item => <option key={item.feature_group} value={"group:" + item.feature_group}>Group · {item.feature_group}</option>)}
          </select>
        </label>
        <dl className="lab-vector">
          {visible.map(item => {
            const alternate = scenario.features.find(test => test.name === item.name);
            return <div key={item.name}><dt>{driverName(item)}</dt><dd>{feedValue(item)}{alternate && <> → {feedValue(alternate)}</>}</dd></div>;
          })}
        </dl>
        <p className="lab-chart-note">The model could use {detail.scenario_support} past days. Each comparison uses readings collected before the chosen time.</p>
      </details>
    </> : <p className="scenario-prompt">Choose from {detail.scenarios.length} historical examples. Your saved forecast stays fixed.</p>}
  </>;
}

function Evolution({ detail, record, risk }: { detail: LabDetail; record: ForecastRecord; risk: LabResponse["risk"] }) {
  const [focus, setFocus] = useState<string | null>(null);
  const evolution = detail.evolution;
  const ordered = [...(evolution?.changes ?? [])].sort((a, b) => Math.abs(b.change) - Math.abs(a.change));
  const selected = ordered.find(item => item.name === focus) ?? ordered[0];
  const reference = detail.features.find(item => item.name === selected?.name);
  const max = Math.max(0.001, ...ordered.map(item => Math.abs(item.change)));
  return <section className="lab-section" aria-labelledby="evolution-title">
    <header className="lab-section-header"><h2 id="evolution-title">Which readings changed?</h2></header>
    {!evolution ? <p>Change attribution needs two consecutive hourly issues from the same model, both reproducible from saved observations.</p> : <>
      <div className="lab-dna-result">
        <div><small>Previous · {utc(evolution.issued_at_utc)}</small><strong>{percent(evolution.probability)}</strong></div>
        <div><small>Selected issue</small><strong>{percent(detail.probability)}</strong></div>
        <div><small>Change</small><strong>{signed(evolution.probability_delta_pp, 2)} pp</strong></div>
      </div>
      <p>Research risk {researchRiskName(evolution.risk)} → {risk ? researchRiskName(risk) : "Unavailable"} · Data quality {evolution.quality ?? "unknown"} → {record.quality?.state ?? "unknown"}</p>
      <div className="lab-waterfall" aria-label="Changes in signed contributions">
        {ordered.map(item => <button key={item.name} className="lab-waterfall-row" aria-pressed={selected.name === item.name}
          type="button" onClick={() => setFocus(item.name)}><span>{item.label}</span>
          <span className="lab-waterfall-track" aria-hidden="true"><i className="lab-zero" style={{ left: "50%" }} />
            <i className={item.change < 0 ? "lab-minus" : "lab-plus"} style={{
              left: (item.change < 0 ? 50 + 50 * item.change / max : 50) + "%", width: 50 * Math.abs(item.change) / max + "%",
            }} /></span><code>{signed(item.change)}</code>
        </button>)}
      </div>
      {reference && <p><strong>{selected.label}</strong> moved from {feedValue(reference, selected.previous_value)} to {feedValue(reference, selected.value)}. Its contribution changed by {signed(selected.change)} log odds.</p>}
    </>}
  </section>;
}
