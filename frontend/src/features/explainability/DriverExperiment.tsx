import { useState } from "react";
import type { ForecastRecord } from "../../api/types/contracts";
import "../forecastEvidence.css";

type Explanation = NonNullable<ForecastRecord["explanation"]>;
const names: Record<string, string> = {
  background: "Background X-rays",
  "recent activity": "Recent solar activity",
};

function Experiment({ explanation }: { explanation: Explanation }) {
  const [neutralized, setNeutralized] = useState<string[]>([]);
  const saved = explanation.output_value;
  const adjustment = explanation.contributions
    .filter(item => neutralized.includes(item.feature_group))
    .reduce((sum, item) => sum + item.value, 0);
  const adjusted = saved - adjustment;
  const format = (n: number) => n.toFixed(3);
  return (
    <details className="forecast-evidence driver-experiment">
      <summary>Try a model driver experiment</summary>
      <p>Switch off a driver to set its recorded contribution to zero and see how the model score changes.</p>
      <fieldset>
        <legend>Include each driver</legend>
        {explanation.contributions.map(item => {
          const group = item.feature_group;
          return (
            <label key={group}>
              <input type="checkbox" checked={!neutralized.includes(group)} onChange={event => {
                const restore = event.target.checked;
                setNeutralized(previous => restore ? previous.filter(name => name !== group) : [...previous, group]);
              }} />
              {names[group.replaceAll("_", " ")] ?? group.replaceAll("_", " ")}
            </label>
          );
        })}
      </fieldset>
      <dl className="evidence-comparison" aria-live="polite">
        <div><dt>Saved model score</dt><dd>{format(saved)}</dd></div>
        <div><dt>Experiment score</dt><dd>{format(adjusted)}</dd></div>
      </dl>
      <button className="replay-control-button" type="button" onClick={() => setNeutralized([])} disabled={neutralized.length === 0}>
        Reset drivers
      </button>
      <p className="evidence-note">Hypothetical score in log odds before calibration. The issued forecast and observations stay fixed.</p>
    </details>
  );
}

export default function DriverExperiment({ record }: { record: ForecastRecord }) {
  const explanation = record.explanation;
  if (record.probability == null || record.availability === "unavailable"
    || explanation?.scale !== "log_odds" || !explanation.contributions.length) return null;
  const total = explanation.contributions.reduce((sum, item) => sum + item.value, explanation.base_value);
  const tolerance = 1e-8 * Math.max(1, Math.abs(explanation.output_value));
  if (!(Math.abs(total - explanation.output_value) <= tolerance)) return null;
  return <Experiment key={record.forecast_id} explanation={explanation} />;
}
