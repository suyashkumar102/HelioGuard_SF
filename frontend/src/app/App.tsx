import { useCallback, useEffect, useMemo, useState } from "react";
import { getConfiguredAdapter } from "../api/adapter";
import FeatureDetailPage from "../features/detail/FeatureDetailPage";
import { useCustomCursor } from "../hooks/useCustomCursor";
import RouteLink from "./RouteLink";
import { appNavigation, readRoute, routePath, type AppRoute, type DetailRoute } from "./routes";

export default function App() {
  const [route, setRoute] = useState<AppRoute>(() => readRoute(window.location.pathname));
  const [landingMounted, setLandingMounted] = useState(() => route === "home");
  const adapter = useMemo(() => getConfiguredAdapter(), []);
  const { dotRef, ringRef } = useCustomCursor();

  useEffect(() => {
    const onPopState = () => {
      const next = readRoute(window.location.pathname);
      setRoute(next);
      if (next === "home") setLandingMounted(true);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    if (window.scrollY !== 0) window.scrollTo({ top: 0, behavior: "auto" });
    if (route !== "home") {
      document.getElementById("feature-detail-title")?.focus({ preventScroll: true });
    }
  }, [route]);

  const navigate = useCallback((next: AppRoute) => {
    const path = routePath(next);
    if (window.location.pathname !== path) window.history.pushState(null, "", path);
    setRoute(next);
    if (next === "home") setLandingMounted(true);
    else document.body.classList.remove("in-features");
  }, []);

  return (
    <div className="app-shell">
      <div className="cursor-dot" ref={dotRef} aria-hidden="true" />
      <div className="cursor-ring" ref={ringRef} aria-hidden="true">
        <span className="cursor-ring-circle" />
      </div>
      <nav className={`app-view-nav${route === "home" ? "" : " app-view-nav--detail"}`} aria-label="HelioGuard navigation">
        {appNavigation.map(({ route: item, label }) => (
          <RouteLink
            key={item}
            to={item}
            onNavigate={navigate}
            className={route === item ? "is-active" : ""}
            aria-current={route === item ? "page" : undefined}
          >
            {label}
          </RouteLink>
        ))}
      </nav>

      {landingMounted && (
        <div className="landing-shell" hidden={route !== "home"}>
          <LandingPage onNavigate={navigate} />
        </div>
      )}
      {route !== "home" && (
        <FeatureDetailPage
          route={route}
          adapter={adapter}
          onNavigate={navigate}
        />
      )}
    </div>
  );
}

interface LandingPageProps {
  onNavigate: (route: AppRoute) => void;
}

function LandingPage({ onNavigate }: LandingPageProps) {
  useEffect(() => {
    void import("../legacy/legacyApp.js");
    return () => {
      window.dispatchEvent(new CustomEvent("helioguard:legacy-unmount"));
      (window as Window & { __HELIOGUARD_LEGACY_APP__?: boolean }).__HELIOGUARD_LEGACY_APP__ = false;
    };
  }, []);

  return (
    <>
      <div className="film-grain" aria-hidden="true" />

      <header className="hero" id="hero">
        <canvas id="solar-canvas" className="solar-canvas" aria-label="Interactive 3D Solar System" />
        <div className="intro-curtain" id="intro-curtain" aria-hidden="true" />
        <div className="planet-hover-label" id="planet-hover-label" hidden aria-hidden="true">
          <span className="hover-hairline" />
          <div className="hover-text">
            <span className="hover-name" id="hover-name">Earth</span>
            <span className="hover-au" id="hover-au">1.00 AU</span>
          </div>
        </div>
        <div className="hero-brand" id="hero-brand">
          <h1 className="hero-wordmark" id="hero-wordmark">HELIOGUARD</h1>
          <p className="hero-subtitle">Research prototype for forecasting a new full-disk M1.0+ solar flare onset within 24 hours. Explore historical forecast cases; this is not an operational warning.</p>
          <div className="hero-actions">
            <RouteLink className="guide-action" to="replay" onNavigate={onNavigate}>Explore a real forecast <span aria-hidden="true">→</span></RouteLink>
            <RouteLink className="guide-action secondary" to="verification" onNavigate={onNavigate}>See study results</RouteLink>
          </div>
          <p className="hero-context">Illustrative solar-system scene · historical forecast data</p>
        </div>
        <div className="hero-top-right"><span className="mono-dim">Current time · </span><span className="mono-dim" id="hero-utc">00:00:00 UTC</span></div>
        <div className="time-controls" role="group" aria-label="Simulation speed">
          {[
            [0, "Pause"],
            [1, "1x"],
            [10, "10x"],
            [100, "100x"],
          ].map(([speed, label]) => (
            <button type="button" className={`time-btn${speed === 1 ? " is-active" : ""}`} data-speed={speed} key={String(speed)}>
              {label}
            </button>
          ))}
        </div>
        <div className="hero-bottom-right">
          <div className="reset-wrap">
            <span className="reset-label" aria-hidden="true">RESET</span>
            <button type="button" className="reset-btn" id="reset-view-btn" aria-label="Reset view" title="Reset view (R)">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><polyline points="3 3 3 8 8 8" />
              </svg>
            </button>
          </div>
          <a href="#dashboard" className="scroll-cue" id="scroll-cue" aria-label="Scroll to features">
            <span className="scroll-track" aria-hidden="true"><span className="scroll-dot" /></span>
            <span className="scroll-text">SCROLL</span>
          </a>
        </div>
        <aside className="planet-drawer" id="planet-drawer" aria-hidden="true" aria-labelledby="drawer-planet-name">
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
      </header>

      <main className="features-wrapper" id="dashboard">
        <canvas id="features-starfield" className="features-starfield" aria-hidden="true" />
        <nav className="feature-progress" id="feature-progress" aria-label="Feature navigation">
          <div className="progress-ticks">
            {[
              ["feature-forecast", "Live NOAA monitoring"],
              ["feature-shap", "Explainable AI Predictions"],
              ["feature-replay", "Historical Forecast Replay"],
              ["feature-verification", "Forecast Verification & Model Performance"],
              ["feature-supporting", "Supporting Information"],
            ].map(([scene, label], index) => (
              <a href={`#${scene}`} className={`progress-tick${index === 0 ? " is-active" : ""}`} data-scene={scene} data-index={index} aria-label={label} key={scene} />
            ))}
          </div>
          <span className="progress-name" id="progress-name">Live NOAA monitoring</span>
        </nav>
        <div className="scene-sentinels" aria-hidden="true">
          {[
            ["feature-forecast", "Live NOAA monitoring"],
            ["feature-shap", "Explainable AI Predictions"],
            ["feature-replay", "Historical Forecast Replay"],
            ["feature-verification", "Forecast Verification & Model Performance"],
            ["feature-supporting", "Supporting Information"],
          ].map(([id, title], index) => (
            <div className="scene-sentinel" id={id} data-index={index} data-title={title} key={id} />
          ))}
        </div>
        <div className="features-stage" id="features-stage">
          <FeatureScene onNavigate={onNavigate} route="live" className="scene--img-left is-active" scene="feature-forecast" index={0} title="Live NOAA monitoring" kicker="Feature 1 / 5" boxTitle="Live NOAA monitoring" description="Check GOES X-ray measurements, freshness and data quality. Live probabilities are experimental." />
          <FeatureScene onNavigate={onNavigate} route="explainability" className="scene--img-right" scene="feature-shap" index={1} title="Explainable AI Predictions" kicker="Feature 2 / 5" boxTitle="Explainable AI predictions" description="Inspect signed feature contributions to the model score when an explanation is available." />
          <FeatureScene onNavigate={onNavigate} route="replay" className="scene--img-left" scene="feature-replay" index={2} title="Historical Forecast Replay" kicker="Feature 3 / 5" boxTitle="Historical forecast replay" description="Explore past solar observations and what information was available when each 24h M1.0+ onset forecast was issued." />
          <FeatureScene onNavigate={onNavigate} route="verification" className="scene--img-right" scene="feature-verification" index={3} title="Forecast Verification & Model Performance" kicker="Feature 4 / 5" boxTitle="Forecast verification &amp; model performance" description="Compare historical forecasts with XRS persistence and inspect reliability across probability ranges." />
          <FeatureScene onNavigate={onNavigate} route="support" className="scene--img-left" scene="feature-supporting" index={4} title="Supporting Information" kicker="Feature 5 / 5" boxTitle="Supporting information" description="Data provenance and the end-to-end pipeline behind 24-hour M1.0+ onset forecasts." />
        </div>
      </main>

      <section className="ending" id="ending">
        <div className="horizon-stage" aria-hidden="true">
          <div className="sun-rim-glow" />
          <svg className="horizon-svg" viewBox="0 0 1440 340" preserveAspectRatio="none">
            <defs>
              <radialGradient id="earth-atmo" cx="50%" cy="100%" r="75%">
                <stop offset="68%" stopColor="#030509" /><stop offset="88%" stopColor="#0C1C3D" />
                <stop offset="96%" stopColor="#3B82F6" stopOpacity="0.48" /><stop offset="100%" stopColor="#FFC46B" stopOpacity="0.35" />
              </radialGradient>
            </defs>
            <path d="M -100 340 Q 720 90 1540 340 L 1540 360 L -100 360 Z" fill="url(#earth-atmo)" />
            <path d="M -100 340 Q 720 90 1540 340" fill="none" stroke="#60A5FA" strokeOpacity="0.45" strokeWidth="2" />
          </svg>
          <div className="horizon-satellite" aria-hidden="true"><span className="sat-panel" /><span className="sat-core" /><span className="sat-panel" /></div>
        </div>
        <div className="ending-content">
          <h2 className="ending-statement"><span className="reveal-line">What did the model see?</span><span className="reveal-line">Check the forecast.</span></h2>
          <p className="ending-mission reveal-line">Explore how historical X-ray measurements inform flare probabilities, where the model misses events and what still needs live validation.</p>
          <div className="ending-cta-wrap reveal-line"><a href="/replay" className="btn-outline-pill">Replay a historical forecast</a></div>
        </div>
        <footer className="ending-footer">
          <div className="footer-row">
            <span>NOAA GOES and SWPC event reports</span><span>Blue Marble imagery from NASA Earth Observatory</span>
            <span>Research prototype. Not for operational use.</span><span>HELIOGUARD PROJECT</span><span id="footer-utc">00:00:00 UTC</span>
          </div>
        </footer>
      </section>
    </>
  );
}

interface FeatureSceneProps {
  onNavigate: (route: AppRoute) => void;
  route: DetailRoute;
  className: string;
  scene: string;
  index: number;
  title: string;
  kicker: string;
  boxTitle: string;
  description: string;
}

function FeatureScene(props: FeatureSceneProps) {
  return (
    <section className={`feature-scene ${props.className}`} data-scene={props.scene} data-index={props.index} data-title={props.title}>
      <div className="scene-ambient-glow" aria-hidden="true" />
      <div className="scene-media is-fallback" aria-hidden="true">
        <div className="scene-media-parallax">
          <div className="scene-media-fallback" />
        </div>
        <div className="scene-media-grain" />
      </div>
      <div className="scene-box-col">
        <RouteLink
          to={props.route}
          onNavigate={props.onNavigate}
          className="scene-box scene-link"
          aria-label={`Open ${props.title}`}
        >
          <div className="box-stagger">
            <span className="box-kicker">{props.kicker}</span>
            <h2 className="box-title" dangerouslySetInnerHTML={{ __html: props.boxTitle }} />
            <p className="box-desc">{props.description}</p>
          </div>
          <hr className="box-rule" />
          <span className="feature-card-cta">Explore feature <span aria-hidden="true">→</span></span>
        </RouteLink>
      </div>
    </section>
  );
}
