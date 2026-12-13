import { ResearchRiskSummary } from "../ResearchRisk";
import ForecastReliability from "../verification/ForecastReliability";
import DriverExperiment from "../explainability/DriverExperiment";
import ResearchPolicyReplay from "./ResearchPolicyReplay";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import type { HttpAdapter } from "../../api/http";
import type { ForecastCase } from "../../api/types/contracts";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";
import EarthDaylight from "./EarthDaylight";
import { CaseBriefing, RiskPreview } from "./CaseTools";

const InteractiveFlux = lazy(() => import("../live/InteractiveFlux"));
const utc = (value: string) => value.slice(0, 16).replace("T", " ") + " UTC";
const stageTime = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false,
});
const percent = (value: number) => (value * 100).toFixed(1) + "%";

export default function CaseReplay({ adapter, slug }: { adapter: HttpAdapter; slug: string }) {
  const request = useCallback((signal: AbortSignal) => adapter.getCase(slug, signal), [adapter, slug]);
  const response = useAbortableRequest(request);
  if (response.status === "error") return (
    <p className="case-message" role="alert">Couldn’t open this research case.
      {" "}<a href="/replay">Open the first case</a> · <a href="/replay?custom=1">Browse another run</a></p>
  );
  if (response.status !== "success" || response.data.slug !== slug) return (
    <p className="case-message" role="status">Opening the local GOES-18 archive…</p>
  );
  return <PinnedForecast key={slug} data={response.data} adapter={adapter} />;
}

function PinnedForecast({ data, adapter }: { data: ForecastCase; adapter: HttpAdapter }) {
  const { forecast: f, observations, review_at_utc: review, slug } = data;
  const [step, setStep] = useState(0);
  const [result, setResult] = useState<ForecastCase["result"]>(null);
  const [status, setStatus] = useState<"idle" | "loading" | "error">("idle");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  const times = [f.issued_at_utc, f.horizon_end_utc, review];
  const drivers = [...(f.explanation?.contributions ?? [])].sort((a,b) => Math.abs(b.value) - Math.abs(a.value)).slice(0, 2);
  const latest = observations.filter(r => r.band === "xrs_b" && r.flux_w_m2 !== null && !r.quality_flags.length).at(-1);
  const browse = new URLSearchParams({ run: f.run_id, start: f.issued_at_utc, end: review });
  const warning = f.probability >= data.threshold;

  function move(next: number) {
    pending.current?.abort();
    setStatus("idle");
    setResult(null);
    setStep(next);
  }

  async function reveal() {
    if (step !== 2 || result || status === "loading") return;
    const controller = new AbortController();
    pending.current = controller;
    setStatus("loading");
    try {
      const scored = await adapter.getCase(slug, controller.signal, review);
      if (controller.signal.aborted) return;
      if (!scored.result || scored.forecast.forecast_id !== f.forecast_id) {
        setStatus("error");
        return;
      }
      setResult(scored.result);
      setStatus("idle");
    } catch {
      if (!controller.signal.aborted) setStatus("error");
    }
  }

  return (
    <section className="case-replay" aria-label="Historical forecast case">
      <div className="case-menu">
        <span className="case-tag">Historical forecast · GOES-18</span>
        <nav aria-label="Historical cases">
          <a aria-current={slug === "aug-07" ? "page" : undefined} href="/replay">07 Aug 2025</a>
          <a aria-current={slug === "aug-02" ? "page" : undefined} href="/replay?case=aug-02">02 Aug 2025</a>
          <a href="/verification">See study results →</a>
        </nav>
      </div>
      <div className="case-grid">
        <article className="case-card">
          <div className="case-issued">Issued <time>{utc(f.issued_at_utc)}</time></div>
          <h2>Chance of a new M1.0+ flare in 24 hours</h2>
          <div className="case-prob">
            <div><strong>{percent(f.probability)}</strong>HelioGuard</div>
            <div><strong>{percent(data.persistence_probability)}</strong>XRS persistence</div>
          </div>
          {data.risk && <ResearchRiskSummary risk={data.risk} horizonEnd={f.horizon_end_utc} />}
          <ForecastReliability record={f} probability={f.probability} adapter={adapter} />
          <div className="case-drivers">
            <span className="case-tag">Model drivers · raw log-odds</span>
            {drivers.map(d => <div key={d.feature_group}>
              <span>{d.feature_group}</span>
              <b className={d.value < 0 ? "negative" : ""}>{d.value > 0 ? "+" : ""}{d.value.toFixed(3)}</b>
            </div>)}
          </div>
          <DriverExperiment record={f} />
          <p className="case-quality">{f.quality?.state === "normal" ? "Inputs passed quality checks" : "Check input quality"}
            {f.quality?.latest_age_minutes != null && <> · latest minute closed {f.quality.latest_age_minutes} min before issue</>}.
            {" "}<a href="#trace">View readings ↓</a></p>
        </article>
        <aside className="case-earth">
          <EarthDaylight cursorMs={Date.parse(result?.event.onset_at_utc ?? times[step])} atOnset={Boolean(result)} />
          <p>Flare X-rays can disrupt high-frequency radio on Earth’s sunlit side.
            The globe shows illumination only. {result ? "It is set to the recorded onset." : "It follows the replay clock."}</p>
        </aside>
      </div>
      <div className="case-clock" data-step={step}>
        <div className="case-issued">Replay clock <time aria-live="polite">{utc(times[step])}</time></div>
        <div className="case-steps" role="group" aria-label="Set replay clock">
          {["Issue", "+24 hours", "Verification"].map((label,i) =>
            <button key={label} aria-pressed={step === i} onClick={() => move(i)}
              data-complete={step > i} title={utc(times[i])}
              onKeyDown={event => {
                const next = event.key === "ArrowRight" ? i + 1 : event.key === "ArrowLeft" ? i - 1 : i;
                if (next === i || next < 0 || next >= times.length) return;
                event.preventDefault();
                move(next);
                event.currentTarget.parentElement?.querySelectorAll("button")[next]?.focus();
              }}>
              <span>{label}</span>
              <time aria-hidden="true" dateTime={times[i]}>{stageTime.format(new Date(times[i]))}</time>
            </button>)}
        </div>
        <div className="clock-message" aria-live="polite">
          {result ? <div className="case-outcome">
            <h3>{result.event.reported_class} flare · {warning ? "Above the study threshold" : "Missed at the study threshold"}</h3>
            <p>Onset <b>{utc(result.event.onset_at_utc)}</b></p>
            <p>Verified {utc(result.outcome.verified_at_utc)}</p>
            <p>The probability was {warning ? "above" : "below"} the {Math.round(data.threshold * 100)}% warning threshold.</p>
          </div> : <>
            <p>{step === 0 ? "The forecast stays fixed while the clock moves." : step === 1
              ? "The 24-hour window has closed. The catalogue is still pending."
              : "The catalogue review time has arrived. You can now check this forecast."}</p>
            {status === "error" && <p role="alert">No matching verified record was returned. Try again.</p>}
          </>}
        </div>
        <div className="case-actions">
          {step !== 2 && <button className="guide-action" onClick={() => move(step + 1)}>
            {step === 0 ? "Advance 24 hours" : "Advance to verification"} →</button>}
          {!result && <button className="guide-action" disabled={step !== 2 || status === "loading"} onClick={reveal}>
            {status === "loading" ? "Checking…" : "Reveal verified outcome"}</button>}
          {result && <a className="guide-action" href={slug === "aug-07" ? "/replay?case=aug-02" : "/replay"}>Compare the other case →</a>}
          {step > 0 && <button className="guide-action secondary" onClick={() => move(0)}>Reset</button>}
        </div>
      </div>
      <section id="trace" className="case-trace">
        <div><h2>What the model could see</h2>
          <p>GOES X-ray flux · W/m² · logarithmic scale · last six hours of available readings · input cutoff {utc(f.input_cutoff_utc)}.
            {latest && <> Latest XRS-B at {latest.sample_at_utc.slice(11,16)} UTC · {latest.flux_w_m2?.toExponential(3)} W/m².</>}</p>
        </div>
        <Suspense fallback={<p>Loading the issue-time trace…</p>}>
          <InteractiveFlux observations={observations} loading={false} />
        </Suspense>
        <details>
          <summary>Sources, assumptions and forecast identifiers</summary>
          <p>Retrospective reconstruction using NOAA GOES-18 one-minute flux. Availability is estimated at four minutes after each minute closes. The trace stays at issue time throughout the replay.</p>
          <p>XRS persistence uses the smoothed historical event rate for days with or without an M-level peak in the preceding 24 hours. Signed contributions explain the logistic model before sigmoid calibration. They are associations, not evidence of physical causes.</p>
          <p>The target window ends at {utc(f.horizon_end_utc)}. We wait for both reconstructed SWPC daily reports before scoring this window. Verification time is reconstructed, not a measured receipt time.</p>
          <p>Run {f.run_id} · forecast {f.forecast_id} · model {f.bundle_id}</p>
          {latest && <p>{latest.product_id} · last sample {latest.raw_ref}</p>}
          {result && <p>SWPC {result.event.event_id} · available {utc(result.event.available_at_utc)} · {result.event.raw_ref}</p>}
        </details>
        <nav><a href={"/replay?" + browse}>Browse the full timeline</a> · <a href="/replay?custom=1">Choose another run</a> · <a href="/support">Methods and data</a></nav>
      </section>
      <ResearchPolicyReplay data={data} adapter={adapter} result={result} />
      <section className="case-tools" aria-label="Forecast research tools">
        <RiskPreview probability={f.probability} threshold={data.threshold} />
        <CaseBriefing data={data} result={result} adapter={adapter} />
      </section>
    </section>
  );
}
