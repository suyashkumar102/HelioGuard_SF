import LiveView from "../live/LiveView";
import ReplayView from "../replay/ReplayView";
import CaseReplay from "../replay/CaseReplay";
import Support from "./Support";
import ExplainabilityView from "../explainability/ExplainabilityView";
import VerificationView from "../verification/VerificationView";
import type { ApiAdapter } from "../../api/adapter";
import { detailArtwork } from "./detailArtwork";
import "./detailArtwork.css";
import type { DetailRoute } from "../../app/routes";

interface FeatureDetailPageProps {
  route: DetailRoute;
  adapter: ApiAdapter;
}

const details: Record<DetailRoute, {
  title: string;
  description: string;
}> = {
  live: {
    title: "Know the Sun, 24 hours ahead",
    description: "A 24-hour forecast of M-class or stronger solar flares from NOAA GOES X-ray observations.",
  },
  explainability: {
    title: "Understand the flare forecast",
    description: "See what the satellite readings tell us about the chance of a strong solar flare.",
  },
  replay: {
    title: "Historical Forecast Replay",
    description: "Explore historical observations and forecasts as they were available at issue time.",
  },
  verification: {
    title: "Forecast Verification & Model Performance",
    description: "Verification of historical M1.0+ onset forecasts.",
  },
  support: {
    title: "Supporting Information",
    description: "Data sources, provenance and how the forecasting pipeline is organized.",
  },
};

export default function FeatureDetailPage({ route, adapter }: FeatureDetailPageProps) {
  const detail = details[route];
  const isExplainability = route === "explainability";
  const artwork = detailArtwork[route];
  const params = new URLSearchParams(window.location.search);

  return (
    <main
      className={isExplainability ? "feature-detail feature-detail--explainability" : "feature-detail"}
      data-feature={route}
      aria-labelledby="feature-detail-title"
    >
      {!isExplainability && <div className="feature-detail-backdrop feature-detail-backdrop--artwork" aria-hidden="true">
        <img
          key={route}
          src={artwork.small}
          srcSet={artwork.small + " 768w, " + artwork.large + " 1536w"}
          sizes="(max-width: 760px) 100vw, 75vw"
          decoding="async"
          alt=""
        />
        <div className="feature-detail-shade" />
      </div>}

      <header className="feature-detail-heading">
        <h1 id="feature-detail-title" tabIndex={-1}>{detail.title}</h1>
        {route !== "replay" && route !== "verification" && <p className="detail-description">{detail.description}</p>}
      </header>

      <section className={`feature-detail-content feature-detail-content--${route}`}>
        {route === "live" ? (
          <LiveView adapter={adapter} />
        ) : route === "replay" ? (
          adapter.mode === "http" && !params.has("run") && !params.has("custom")
            ? <CaseReplay adapter={adapter} slug={params.get("case") ?? "aug-07"} />
            : <ReplayView adapter={adapter} />
        ) : route === "explainability" ? (
          <ExplainabilityView adapter={adapter} />
        ) : route === "verification" ? (
          <VerificationView adapter={adapter} />
        ) : (
          <Support />
        )}
      </section>
      {!isExplainability && <footer className="feature-detail-credit">{artwork.caption}</footer>}
    </main>
  );
}
