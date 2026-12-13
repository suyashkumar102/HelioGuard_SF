import { useState } from "react";
import type { Verification } from "../../api/types/contracts";

type View = Verification["verification"];

const display = (value: number | null) => value == null ? "—" : value.toFixed(4);
const percent = (value: number) => (100 * value).toFixed(1) + "%";

export function ResearchEvidence({ view }: { view: View }) {
  const study = view.study;
  if (!study) return null;
  const startMs = Date.parse(study.audit_start_utc);
  const dates = new URLSearchParams({
    run: view.run_id,
    start: new Date(startMs + 6 * 86400_000).toISOString(),
    end: study.audit_stop_utc,
  });
  const primary = view.methods.selected;
  const baseline = view.methods.xrs_persistence;
  const modelScore = primary?.brier_score;
  const referenceScore = baseline?.brier_score;
  const quiet = view.quiet_summary;
  return (
    <article className="science-card study-evidence">
      <div>
        <span className="science-kicker">RETROSPECTIVE DEVELOPMENT AUDIT</span>
        {modelScore != null && referenceScore != null && referenceScore > 0 && primary.support_count === baseline.support_count && (
          <div className="score-pair">
            <div>Model Brier<strong>{modelScore.toFixed(3)}</strong>
              <i style={{ width: (100 * modelScore / Math.max(modelScore, referenceScore)) + "%" }} /></div>
            <div>XRS persistence<strong>{referenceScore.toFixed(3)}</strong>
              <i style={{ width: (100 * referenceScore / Math.max(modelScore, referenceScore)) + "%" }} /></div>
            <p><strong>{Math.round(Math.abs(1 - modelScore / referenceScore) * 100)}%</strong>{" "}
              <span>{modelScore === referenceScore ? "difference in" : modelScore < referenceScore ? "lower" : "higher"} mean squared probability error across {primary.support_count.toLocaleString("en-US")} matched historical hours.</span></p>
            <small>Lower Brier scores are better. The reference uses the previous day’s X-ray activity.</small>
          </div>
        )}
        {quiet && (
          <p className="quiet-limit">
            <strong>{study.quiet_proxy_hours}-hour quiet period · {quiet.distinct_onsets > 0
              ? `${quiet.detected_onsets} of ${quiet.distinct_onsets} first onsets detected.`
              : "No eligible first onsets to evaluate."}</strong>
            {quiet.distinct_onsets > 0 && ` The model missed ${quiet.missed_onsets} at the ${Math.round(study.threshold * 100)}% threshold.`}
            {" Live performance remains unproven."}
          </p>
        )}
        <details className="study-method"><summary>Model, calibration and audit dates</summary>
        <h2>GOES-18 · {study.model.replaceAll("_", " ")} · {study.calibration} mapping</h2>
        <p>{study.target}. Observations use reconstructed arrival times.</p>
        <p>{study.audit_start_utc.slice(0, 10)} to {study.audit_stop_utc.slice(0, 10)} (exclusive)
          · {study.distinct_onsets} distinct onsets in overlapping hourly windows.</p>
        {primary && <p>Brier score {display(primary.brier_score)} · skill vs training climatology {display(primary.brier_skill_vs_reference)} · decision threshold {percent(study.threshold)}</p>}
        </details>
        <div className="study-links"><a className="guide-action" href="/replay">Open guided replay</a><a href={"/replay?" + dates}>Explore the historical forecasts</a></div>
      </div>
      <ReliabilityDiagram bins={view.reliability_bins} />
    </article>
  );
}

function ReliabilityDiagram({ bins }: { bins: View["reliability_bins"] }) {
  const [selected, select] = useState<number | null>(null);
  const active = bins.find(bin => bin.lower === selected);
  const x = (value: number) => 51 + value * 242;
  const y = (value: number) => 256 - value * 242;
  const ticks = [0, .25, .5, .75, 1];
  return (
    <figure className="study-reliability">
      <h2>Forecast reliability</h2>
      <svg viewBox="0 0 320 305" role="img" aria-label="Reliability diagram with weekly bootstrap intervals">
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={x(0)} x2={x(1)} y1={y(tick)} y2={y(tick)} stroke="currentColor" opacity=".18" />
            <line y1={y(0)} y2={y(1)} x1={x(tick)} x2={x(tick)} stroke="currentColor" opacity=".18" />
            <text x={x(tick)} y="273" textAnchor="middle">{Math.round(tick * 100)}%</text>
            <text x="44" y={y(tick) + 3} textAnchor="end">{Math.round(tick * 100)}%</text>
          </g>
        ))}
        <line x1={x(0)} x2={x(1)} y1={y(0)} y2={y(1)} stroke="currentColor" strokeDasharray="4 4" />
        <text x="172" y="295" textAnchor="middle">Forecast probability</text>
        <text transform="translate(10 135) rotate(-90)" textAnchor="middle">Observed frequency</text>
        {bins.map((bin) => {
          if (!bin.n || bin.mean_probability === null || bin.observed_rate === null) return null;
          const interval = bin.observed_rate_interval;
          return (
            <g key={bin.lower} tabIndex={0} aria-label={`${percent(bin.mean_probability)} forecast, ${percent(bin.observed_rate)} observed across ${bin.n} hours`}
              onFocus={() => select(bin.lower)} onPointerEnter={() => select(bin.lower)}
              onClick={() => select(bin.lower)} transform={`translate(${x(bin.mean_probability)}, 0)`}>
              {interval && <line y1={y(interval[0])} y2={y(interval[1])} stroke="#8cc5ff" strokeWidth="2" />}
              <circle cy={y(bin.observed_rate)} r="10" fill={selected === bin.lower ? "#ffbc5838" : "transparent"} />
              <circle cy={y(bin.observed_rate)} r={selected === bin.lower ? 5 : 4} fill="#ffbc58">
                <title>{percent(bin.mean_probability)} forecast · {percent(bin.observed_rate)} observed · {bin.n} hours</title>
              </circle>
            </g>
          );
        })}
      </svg>
      <div className="bin-note" aria-live="polite">
        {active && active.mean_probability != null && active.observed_rate != null
          ? <><strong>{percent(active.mean_probability)} forecast</strong> · {percent(active.observed_rate)} observed across {active.n} hours
            {active.observed_rate_interval && <> · 95% interval {active.observed_rate_interval.map(percent).join("–")}</>}</>
          : "Focus or tap a point to inspect forecast and observed rates."}
      </div>
      <figcaption>The diagonal marks perfect agreement. Bars show 95% intervals for observed frequency using resampled UTC weeks, where supported.</figcaption>
    </figure>
  );
}

export function ComparisonTable({ view }: { view: View }) {
  const methods = Object.entries(view.methods).filter(([name]) => !["identity", "sigmoid"].includes(name));
  methods.sort(([a], [b]) => Number(b === "selected") - Number(a === "selected"));
  return (
    <div className="study-table-scroll">
      <table className="science-table">
        <caption>Matched development hours · lower Brier and log loss are better</caption>
        <thead>
          <tr>{["Method", "Hours", "Brier", "Skill", "Log loss", "Average precision", "TSS", "Precision", "Recall", "False-alarm ratio", "False-positive rate"].map((label) =>
            <th key={label} scope="col">{label}</th>)}</tr>
        </thead>
        <tbody>
          {methods.map(([name, row]) => (
            <tr key={name}>
              <th scope="row">{name.replaceAll("_", " ")}</th><td>{row.support_count}</td>
              {[row.brier_score, row.brier_skill_vs_reference, row.log_loss, row.average_precision,
                row.true_skill_statistic, row.precision, row.recall, row.false_alarm_ratio, row.false_positive_rate].map((value, i) =>
                <td key={i}>{display(value)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
