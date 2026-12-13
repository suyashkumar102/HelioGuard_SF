import { useCallback, useEffect, useMemo, useState } from "react";
import { getConfiguredAdapter } from "../api/adapter";
import FeatureDetailPage from "../features/detail/FeatureDetailPage";
import { useCustomCursor } from "../hooks/useCustomCursor";
import SolarSystemScene from "../features/solar-system/SolarSystemScene";
import RouteLink from "./RouteLink";
import { featureArtwork } from "./featureArtwork";
import { appNavigation, readRoute, routePath, type AppRoute, type DetailRoute } from "./routes";

function UtcClock() {
  const [time, setTime] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setTime(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return <time className="utc-clock" dateTime={time.toISOString()}>
    {time.toISOString().slice(11, 19)} UTC
  </time>;
}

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
    if (window.location.pathname === path) window.scrollTo({ top: 0 });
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
      <div className="observatory-header">
        <RouteLink to="home" onNavigate={navigate} className="identity" aria-label="HelioGuard main page">
          <span aria-hidden="true" />HELIOGUARD
        </RouteLink>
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
        <UtcClock />
      </div>

      {landingMounted && (
        <div className="landing-shell" hidden={route !== "home"}>
          <LandingPage active={route === "home"} onNavigate={navigate} />
        </div>
      )}
      {route !== "home" && (
        <FeatureDetailPage
          route={route}
          adapter={adapter}
        />
      )}
    </div>
  );
}

interface LandingPageProps {
  active: boolean;
  onNavigate: (route: AppRoute) => void;
}

function LandingPage({ active, onNavigate }: LandingPageProps) {
  useEffect(() => {
    let mounted = true;
    let dispose: (() => void) | undefined;
    void import("../legacy/legacyApp.js").then(({ mountLegacyLanding }) => {
      if (mounted) dispose = mountLegacyLanding();
    });
    return () => {
      mounted = false;
      dispose?.();
    };
  }, []);

  return (
    <>
      <div className="film-grain" aria-hidden="true" />

      <header className="hero" id="hero">
        <div className="hero-starlight" aria-hidden="true" />
        <SolarSystemScene active={active} onOpenLive={() => onNavigate("live")} />
        <div className="intro-curtain" id="intro-curtain" aria-hidden="true" />
        <div className="hero-brand" id="hero-brand">
          <h1 className="hero-wordmark" id="hero-wordmark" aria-label="HELIOGUARD">HELIOGUARD</h1>
          <p className="hero-subtitle">Will an M-class or stronger solar flare begin in the next 24 hours?</p>
          <p className="hero-intro">Follow the X-rays measured by NOAA satellites, explore the model’s forecast and see what happened next.</p>
          <div className="hero-actions">
            <a className="guide-action" href="/replay">Explore a real forecast <span aria-hidden="true">→</span></a>
            <a className="guide-action secondary" href="/verification">See study results</a>
          </div>
        </div>
        <div className="hero-bottom-right">
          <a href="#dashboard" className="scroll-cue" id="scroll-cue" aria-label="Scroll to features">
            <span className="scroll-track" aria-hidden="true"><span className="scroll-dot" /></span>
            <span className="scroll-text">SCROLL</span>
          </a>
        </div>
      </header>

      <main className="features-wrapper" id="dashboard">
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
            <a href="https://cloud.solarsystemscope.com/textures/">Planetary textures · Solar System Scope, CC BY 4.0</a>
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
  const artwork = featureArtwork[props.route];
  return (
    <section className={`feature-scene ${props.className}`} data-scene={props.scene} data-index={props.index} data-title={props.title} inert={props.index !== 0}>
      <div className="scene-ambient-glow" aria-hidden="true" />
      <div className="scene-media" aria-hidden="true">
        <div className="scene-media-parallax">
          <img
            className="scene-media-img"
            src={artwork.small}
            srcSet={artwork.small + " 1280w, " + artwork.large + " 1920w"}
            sizes="(max-width: 900px) 100vw, 77vw"
            loading="lazy"
            decoding="async"
            alt=""
          />
        </div>
        <div className="scene-photo-shade" />
      </div>
      <span className="scene-credit">{artwork.caption}</span>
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
          <span className="feature-card-cta">Explore feature <span aria-hidden="true">→</span></span>
        </RouteLink>
      </div>
    </section>
  );
}
