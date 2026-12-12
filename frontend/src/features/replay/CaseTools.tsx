import { useCallback, useId, useState } from "react";
import type { HttpAdapter } from "../../api/http";
import type { ForecastCase } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";
import { formatUtc } from "../live/LiveView";

const percent = (value: number) => `${(value * 100).toFixed(1)}%`;
const riskLabels = ["Moderate", "High", "Critical"] as const;
const initialCuts = ["25", "50", "75"];

export function RiskPreview({ probability, threshold }: { probability: number; threshold: number }) {
  const [cuts, setCuts] = useState(initialCuts);
  const statusId = useId();
  const [moderate, high, critical] = cuts.map(Number);
  const valid = cuts.every((value) => value.trim() !== "")
    && 0 < moderate && moderate < high && high < critical && critical <= 100;
  const category = probability >= critical / 100 ? "Critical"
    : probability >= high / 100 ? "High" : probability >= moderate / 100 ? "Moderate" : "Low";

  return (
    <details className="case-tool">
      <summary>Preview risk thresholds</summary>
      <p>These example thresholds classify this saved forecast. The study cutoff is {percent(threshold)}. Warning history and burden require a separate policy evaluation.</p>
      <fieldset className="risk-preview-fields">
        <legend>Research preview cutoffs (%)</legend>
        {riskLabels.map((label, index) => (
          <label key={label}>{label}
            <input type="number" min="0" max="100" step="any" value={cuts[index]}
              aria-describedby={statusId} aria-invalid={!valid}
              onChange={(event) => {
                const { value } = event.target;
                setCuts((old) => old.map((cut, i) => i === index ? value : cut));
              }} />
          </label>
        ))}
      </fieldset>
      <p id={statusId} aria-live="polite">
        {valid ? <>Preview category at {percent(probability)} <strong>{category}</strong></>
          : "Enter ordered thresholds greater than 0, with Critical at or below 100."}
      </p>
      <button type="button" className="replay-control-button" onClick={() => setCuts(initialCuts)}>Reset preview thresholds</button>
    </details>
  );
}

const briefingQuestions = [
  ["drivers", "What influenced this estimate?"],
  ["baseline", "How does the comparison forecast work?"],
  ["quality", "What had arrived before issue?"],
  ["outcome", "What has been verified?"],
] as const;

export function CaseBriefing({ data, result, adapter }: {
  data: ForecastCase; result: ForecastCase["result"]; adapter: HttpAdapter;
}) {
  const [question, setQuestion] = useState<(typeof briefingQuestions)[number][0]>("drivers");
  const [opened, setOpened] = useState(false);
  const questionId = useId();
  const { forecast, persistence_probability } = data;
  const drivers = forecast.explanation?.contributions ?? [];
  const request = useCallback((signal: AbortSignal) => adapter.getCaseBriefing(data.slug, question, signal),
    [adapter, data.slug, question]);
  const answer = useAbortableRequest(request, [question], { execute: opened && question !== "outcome" }).data;
  const checked = answer?.forecast_id === forecast.forecast_id && answer.intent === question;

  return (
    <details className="case-tool" onToggle={e => setOpened(e.currentTarget.open)}>
      <summary>Ask about this forecast</summary>
      <div className="briefing-question">
        <label htmlFor={questionId}>Question</label>
        <select id={questionId} value={question} onChange={(event) => {
          const selected = briefingQuestions.find(([key]) => key === event.target.value);
          if (selected) setQuestion(selected[0]);
        }}>
          {briefingQuestions.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
        </select>
      </div>
      <div className="briefing-answer" role="status">
        {checked && <><p>{answer.facts.join(" · ")}</p><p>{answer.caveats.join(" ")}</p></>}
        {!checked && question === "drivers" && (
          drivers.length ? <p>The saved probability is {percent(forecast.probability)}. {drivers.map(({ feature_group, value }) =>
            `${feature_group} ${value >= 0 ? "+" : ""}${value.toFixed(3)}`
          ).join(" · ")}. These effects explain the raw score before probability calibration.</p>
            : <p>Model contributions are unavailable for this forecast.</p>
        )}
        {!checked && question === "baseline" && <p>HelioGuard {percent(forecast.probability)} · XRS persistence {percent(persistence_probability)}. Persistence estimates the chance from historical outcomes given whether the preceding 24-hour peak reached M1.0.</p>}
        {!checked && question === "quality" && <p>The cutoff was {formatUtc(forecast.input_cutoff_utc)}. Archive availability is reconstructed at four minutes after each minute closed. <a href="#trace">Inspect the pinned readings</a>.</p>}
        {question === "outcome" && (result
          ? <p>The server verified a {result.event.reported_class} flare beginning {formatUtc(result.event.onset_at_utc)}.</p>
          : <p>Outcome withheld. Advance to verification and use Reveal verified outcome when it is available.</p>)}
      </div>
      <p className="case-tool-source">Offline explanation from this replay’s visible evidence. <a href="/verification">Study reliability and quiet-event results</a>.</p>
    </details>
  );
}
