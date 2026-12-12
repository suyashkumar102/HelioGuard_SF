
import { useEffect, useRef, useState } from "react";
import { createSimulationClock } from "./simulationClock";
import "./solarScene.css";

const bodies = ["Mercury", "Venus", "Earth", "Mars", "Jupiter", "Saturn", "Uranus", "Neptune"];
type SceneStatus = "loading" | "ready" | "fallback";

interface SolarSystemSceneProps {
  active: boolean;
  onOpenLive: () => void;
}

export default function SolarSystemScene({ active, onOpenLive }: SolarSystemSceneProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const activeRef = useRef(active);
  const openLiveRef = useRef(onOpenLive);
  const syncRef = useRef<(() => void) | null>(null);
  const [status, setStatus] = useState<SceneStatus>("loading");

  useEffect(() => {
    activeRef.current = active;
    openLiveRef.current = onOpenLive;
    syncRef.current?.();
  }, [active, onOpenLive]);

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const canvas = root.querySelector("canvas")!;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    const clock = createSimulationClock();
    let frame: number | null = null;
    let inView = true;
    let stopped = false;
    let scene: ReturnType<typeof import("./sceneRenderer").createScene> | undefined;

    function isActive() {
      return activeRef.current && inView && !document.hidden && !stopped;
    }

    function stopFrame() {
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      clock.suspend();
    }

    function wake() {
      if (!scene || frame !== null || !isActive()) return;
      frame = requestAnimationFrame(now => {
        frame = null;
        if (!scene || !isActive()) {
          clock.suspend();
          return;
        }
        const next = clock.advance(now, scene.speed);
        scene.update(next.seconds, next.delta);
        if (scene.needsFrame) wake();
        else clock.suspend();
      });
    }

    function sync() {
      if (isActive()) wake();
      else stopFrame();
    }

    function resize() {
      scene?.resize();
      wake();
    }

    function loseContext(event: Event) {
      event.preventDefault();
      stopFrame();
      scene?.cleanup();
      scene = undefined;
      setStatus("fallback");
    }

    syncRef.current = sync;
    document.addEventListener("visibilitychange", sync);
    window.addEventListener("resize", resize);
    canvas.addEventListener("webglcontextlost", loseContext);
    const observer = typeof IntersectionObserver === "undefined" ? null : new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      sync();
    });
    observer?.observe(root);

    void import("./sceneRenderer").then(({ createScene }) => {
      if (stopped) return;
      scene = createScene(root, { wake, isActive, onOpenLive: () => openLiveRef.current(), prefersReducedMotion: reduced.matches });
      setStatus("ready");
      resize();
    }).catch(() => {
      if (!stopped) setStatus("fallback");
    });

    return () => {
      stopped = true;
      stopFrame();
      observer?.disconnect();
      document.removeEventListener("visibilitychange", sync);
      window.removeEventListener("resize", resize);
      canvas.removeEventListener("webglcontextlost", loseContext);
      scene?.cleanup();
      syncRef.current = null;
    };
  }, []);

  return (
    <div className="solar-scene" ref={rootRef} data-scene-status={status}>
      <div className="solar-fallback" aria-hidden="true" hidden={status === "ready"} />
      <span className="solar-context" title="An illustration of solar activity. Bodies and distances are not to scale.">
        Illustrative solar system · simulated time
      </span>
      {status === "fallback" && <span className="solar-fallback-note" role="status">Static scene · 3D unavailable</span>}
      <canvas id="solar-canvas" className="solar-canvas" aria-label="Interactive 3D Solar System" />
      <div className="planet-hover-label" id="planet-hover-label" hidden aria-hidden="true">
        <span className="hover-hairline" />
        <div className="hover-text">
          <span className="hover-name" id="hover-name">Earth</span>
          <span className="hover-au" id="hover-au">1.00 AU</span>
        </div>
      </div>
      <div className="time-controls" hidden={status !== "ready"} role="group" aria-label="Simulation speed">
        {[
          [0, "Pause"],
          [1, "1x"],
          [10, "10x"],
          [100, "100x"],
        ].map(([speed, label]) => (
          <button type="button" className={`time-btn${speed === 1 ? " is-active" : ""}`} data-speed={speed} aria-pressed={speed === 1} key={String(speed)}>
            {label}
          </button>
        ))}
        <select id="solar-body-picker" aria-label="Explore a planet" defaultValue="">
          <option value="">System view</option>
          {bodies.map((body, index) => <option key={body} value={index}>{body}</option>)}
        </select>
      </div>
      <aside className="planet-drawer" id="planet-drawer" inert aria-hidden="true" aria-labelledby="drawer-planet-name">
        <div className="drawer-header">
          <div><span className="drawer-kicker" id="drawer-kicker">SOLAR SYSTEM BODY</span><h2 className="drawer-title" id="drawer-planet-name">Earth</h2></div>
          <button type="button" className="drawer-back" id="drawer-back-btn">← Back to system</button>
        </div>
        <table className="drawer-table"><tbody id="drawer-facts" /></table>
        <div className="drawer-helioguard" id="drawer-helioguard" hidden>
          <p className="helioguard-line">Research prototype for 24-hour solar flare forecasts.</p>
          <button type="button" className="helioguard-jump" id="drawer-forecast-link">Open NOAA monitoring →</button>
        </div>
      </aside>
      <div className="solar-reset" hidden={status !== "ready"}>
        <div className="reset-wrap">
          <span className="reset-label" aria-hidden="true">RESET</span>
          <button type="button" className="reset-btn" id="reset-view-btn" aria-label="Reset view" title="Reset view (R)">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><polyline points="3 3 3 8 8 8" />
            </svg>
          </button>
        </div>
      </div>
    </div>
  );
}
