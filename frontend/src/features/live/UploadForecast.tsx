import { useEffect, useRef, useState, type FormEvent } from "react";
import type { HttpAdapter } from "../../api/http";
import type { UploadForecast as ForecastResult } from "../../api/types/contracts";

const percent = new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 1 });
const reasons: Record<string, string> = {
  insufficient_coverage: "Too few usable observations. Add the preceding NOAA daily files to cover 72 hours.",
  partial_coverage: "The model issued a probability with some gaps in its inputs.",
  stale_observations: "The latest usable XRS-B reading was too old at the reconstructed issue time.",
  no_visible_samples: "No usable XRS-B measurements were available in the model window.",
  bundle_vintage: "The reconstructed issue falls before this model’s research cutoff.",
};

function flux(value: number | null) {
  return value === null ? "Unavailable" : value.toExponential(3) + " W/m²";
}

export default function UploadForecast({ adapter, formatUtc }: {
  adapter: HttpAdapter;
  formatUtc: (value: string | null) => string;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [result, setResult] = useState<ForecastResult | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  function updateSelection(next: File[]) {
    setResult(null);
    setError("");
    setFiles(next);
  }

  function addFiles(incoming: File[]) {
    if (request.current || !incoming.length) return;
    setResult(null);
    if (incoming.some(file => !file.name.endsWith(".nc") || !file.size)) {
      setError("Choose nonempty NOAA .nc files. Extract ZIP downloads before adding files.");
      return;
    }
    const selection = new Map(files.map(file => [file.name, file]));
    for (const file of incoming) selection.set(file.name, file);
    const next = Array.from(selection.values());
    if (next.length > 8 || next.reduce((total, file) => total + file.size, 0) > 48 * 1024 * 1024) {
      setError("Select up to eight NOAA files totaling 48 MiB or less.");
      return;
    }
    updateSelection(next);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!files.length || request.current) return;
    setError("");
    setResult(null);
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    try {
      const scored = await adapter.scoreUploadedForecast(files, controller.signal);
      if (!controller.signal.aborted) setResult(scored);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(failure instanceof Error ? failure.message : "The forecast could not be calculated.");
      }
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <details id="upload-files" className="provenance-fold upload-forecast">
      <summary>Score uploaded NOAA files</summary>
      <p id="upload-forecast-help">
        Add three consecutive daily files, together or one at a time, or one annual file.
        Use NOAA GOES-18 operational one-minute XRS files (.nc). The model needs 72 hours
        of usable history for a 24-hour M1.0+ flare estimate.
      </p>
      <form onSubmit={submit}>
        <label className="upload-drop" onDragOver={event => event.preventDefault()}
          onDrop={event => {
            event.preventDefault();
            addFiles(Array.from(event.dataTransfer.files));
          }}>
          <span>Choose NOAA files</span> or drop .nc files here
          <input id="noaa-xrs-files" type="file" aria-label="NOAA X-ray flux files" accept=".nc" multiple
            disabled={pending} aria-describedby="upload-forecast-help" onChange={event => {
              addFiles(Array.from(event.currentTarget.files ?? []));
              event.currentTarget.value = "";
            }} />
        </label>
        {!!files.length && <ul className="upload-names" aria-label="Selected files">
          {files.map(file => <li key={file.name}>
            <span>{file.name}</span>
            <button type="button" disabled={pending} aria-label={`Remove ${file.name}`}
              onClick={() => updateSelection(files.filter(item => item !== file))}>Remove</button>
          </li>)}
        </ul>}
        <span role="status">{files.length} {files.length === 1 ? "file" : "files"} selected</span>
        {!!files.length && <button type="button" className="live-refresh" disabled={pending}
          onClick={() => updateSelection([])}>Clear files</button>}
        <button type="submit" className="live-refresh" disabled={!files.length || pending}>
          {pending ? "Calculating…" : "Run historical forecast"}
        </button>
      </form>
      <div aria-live="polite" aria-busy={pending}>
        {error && <p role="alert" className="upload-forecast-error">{error}</p>}
        {result && <UploadResult result={result} formatUtc={formatUtc} />}
      </div>
    </details>
  );
}

function UploadResult({ result, formatUtc }: {
  result: ForecastResult;
  formatUtc: (value: string | null) => string;
}) {
  const outsideRange = result.applicability?.outside_training_p01_p99 ?? [];
  return (
    <section className="upload-result" aria-label="Historical upload result">
      <h2>{result.probability === null ? "Forecast unavailable" : percent.format(result.probability)}</h2>
      <p>Chance of at least one new M1.0+ flare within 24 hours · Historical research estimate</p>
      {result.reasons.map((reason) => <p key={reason} className="upload-forecast-error">
        {reasons[reason] ?? "The forecast did not pass an input check."}
      </p>)}
      <dl>
        <div><dt>Issue time</dt><dd>{formatUtc(result.issued_at_utc)}</dd></div>
        <div><dt>Forecast window ends</dt><dd>{formatUtc(result.horizon_end_utc)}</dd></div>
        <div><dt>Usable XRS-A / XRS-B over 72 h</dt><dd>
          {percent.format(result.coverage_72h.xrs_a)} / {percent.format(result.coverage_72h.xrs_b)}
        </dd></div>
        <div><dt>Latest usable XRS-B</dt><dd>{flux(result.latest_xrs_b_flux)}
          {result.latest_xrs_b_at_utc && <small>{formatUtc(result.latest_xrs_b_at_utc)}</small>}
        </dd></div>
        <div><dt>Peak usable XRS-B in the last 24 h</dt><dd>{flux(result.peak_xrs_b_24h)}</dd></div>
      </dl>
      {result.explanation && <>
        <h3>What moved the estimate</h3>
        <ul>{result.explanation.contributions.map(({ feature_group, value }) =>
          <li key={feature_group}>{feature_group} <b>{value >= 0 ? "+" : ""}{value.toFixed(3)} raw log-odds</b></li>)}
        </ul>
      </>}
      {outsideRange.length > 0 && <p>Some model inputs fell outside the central 98% of the training data.</p>}
      <details>
        <summary>Input and model provenance</summary>
        <p>Flux window {formatUtc(result.window_start_utc)} to {formatUtc(result.window_end_utc)}.
          Arrival time is reconstructed using {result.assumed_lag_minutes} minutes after each reading’s one-minute bucket closed.</p>
        <p>Model <code>{result.model_id}</code><br />
          {result.model_fit_complete_at_utc && <>
            Fit completed <time dateTime={result.model_fit_complete_at_utc}>{formatUtc(result.model_fit_complete_at_utc)}</time>
            <br />
          </>}
          Manifest SHA-256 <code>{result.manifest_sha256}</code>
        </p>
        <ul>{result.files.map((file, index) => <li key={`${file.sha256}-${index}`}>
          <code>{file.name}</code><br />
          {formatUtc(file.start_utc)} to {formatUtc(file.end_utc)} (exclusive)<br />
          SHA-256 <code>{file.sha256}</code>
        </li>)}</ul>
        <p>Flare outcomes require separate verification against NOAA/SWPC event reports.</p>
      </details>
    </section>
  );
}
