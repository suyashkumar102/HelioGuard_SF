import { useEffect, useRef, useState } from "react";
import { formatUtc } from "../live/LiveView";
import type { DaylightGlobe } from "./daylightGlobe";
import earthTexture from "../../../assets/planets/earth-blue-marble.jpg";
import "./EarthDaylight.css";

export default function EarthDaylight({ cursorMs, atOnset = false }: { cursorMs: number | null; atOnset?: boolean }) {
  const [previewMs] = useState(Date.now);
  const displayMs = cursorMs ?? previewMs;
  const container = useRef<HTMLDivElement>(null);
  const globe = useRef<DaylightGlobe | null>(null);
  const currentCursor = useRef(displayMs);
  const [attempt, setAttempt] = useState(0);
  const [shadow, setShadow] = useState<{ time: number; points: string } | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const timestamp = new Date(displayMs).toISOString();

  useEffect(() => {
    const host = container.current;
    if (!host) return;
    const controller = new AbortController();
    const { signal } = controller;

    async function load(target: HTMLElement) {
      try {
        const { createDaylightGlobe } = await import("./daylightGlobe");
        if (signal.aborted) return;
        const scene = await createDaylightGlobe(target, signal, () => {
          if (!signal.aborted) setStatus("error");
        });
        if (signal.aborted) {
          scene?.destroy();
          return;
        }
        if (scene) {
          globe.current = scene;
          scene.setTime(currentCursor.current);
          setStatus("ready");
        }
      } catch {
        if (!signal.aborted) setStatus("error");
      }
    }

    void load(host);
    return () => {
      controller.abort();
      globe.current?.destroy();
      globe.current = null;
    };
  }, [attempt]);

  useEffect(() => {
    currentCursor.current = displayMs;
    globe.current?.setTime(displayMs);
    if (atOnset) globe.current?.resetView(displayMs);
  }, [displayMs, atOnset]);

  useEffect(() => {
    if (status !== "error") return;
    const controller = new AbortController();
    import("./daylightGlobe").then(({ nightPolygon }) => {
      if (!controller.signal.aborted) setShadow({ time: displayMs, points: nightPolygon(displayMs) });
    }).catch(() => { /* Retry remains available when the entire chunk is missing. */ });
    return () => controller.abort();
  }, [status, displayMs]);

  return (
    <section className="earth-daylight" aria-labelledby="earth-daylight-title">
      <div className="earth-daylight-toolbar">
        <div>
          <h2 id="earth-daylight-title">{atOnset ? "Daylight at observed onset" : cursorMs === null ? "Earth daylight preview" : "Earth daylight"}</h2>
          <time dateTime={timestamp}>{formatUtc(timestamp)}</time>
        </div>
        {status === "ready" && (
          <button type="button" className="replay-control-button" onClick={() => globe.current?.resetView(displayMs)}>
            Reset view
          </button>
        )}
      </div>

      <div className="earth-daylight-frame">
        <div
          ref={container}
          className="earth-daylight-canvas"
          role="group"
          aria-label="Interactive Earth daylight globe"
          hidden={status === "error"}
        />
        {status === "loading" && <p className="earth-daylight-message" role="status">Loading the Earth globe…</p>}
        {status === "error" && (
          <div className="earth-daylight-message" role="status">
            {shadow?.time === displayMs ? (
              <svg viewBox="0 0 360 180" role="img" aria-label="Daylight map with the night side shaded">
                <image href={earthTexture} width="360" height="180" />
                <polygon points={shadow.points} fill="#010517" opacity=".82" />
              </svg>
            ) : <p>The Earth globe couldn’t load in this browser.</p>}
            {shadow?.time === displayMs && <p>2D daylight map · night side shaded</p>}
            <button type="button" className="replay-control-button" onClick={() => {
              setStatus("loading");
              setAttempt((count) => count + 1);
            }}>
              Try again
            </button>
          </div>
        )}
      </div>

      <div className="earth-daylight-caption">
        {status === "ready" && <span>Drag or use arrow keys to rotate</span>}
        <span>Basemap by <a href="https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography-bathymetry/#january" target="_blank" rel="noreferrer">NASA Earth Observatory</a></span>
      </div>
    </section>
  );
}
