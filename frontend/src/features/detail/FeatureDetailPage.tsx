import LiveView from "../live/LiveView";
import ReplayView from "../replay/ReplayView";
import CaseReplay from "../replay/CaseReplay";
import Support from "./Support";
import ExplainabilityView from "../explainability/ExplainabilityView";
import VerificationView from "../verification/VerificationView";
import type { ApiAdapter } from "../../api/adapter";
import RouteLink from "../../app/RouteLink";
import type { DetailRoute, AppRoute } from "../../app/routes";

interface FeatureDetailPageProps {
  route: DetailRoute;
  adapter: ApiAdapter;
  onNavigate: (route: AppRoute) => void;
}

const details: Record<DetailRoute, {
  number: string;
  title: string;
  description: string;
}> = {
  live: {
    number: "01",
    title: "Live NOAA monitoring",
    description: "GOES X-ray measurements and their latest recorded arrival time.",
  },
  explainability: {
    number: "02",
    title: "Why this forecast?",
    description: "See which solar measurements raised or lowered the model’s score.",
  },
  replay: {
    number: "03",
    title: "Historical Forecast Replay",
    description: "Explore historical observations and forecasts as they were available at issue time.",
  },
  verification: {
    number: "04",
    title: "Forecast Verification & Model Performance",
    description: "Verification of historical M1.0+ onset forecasts.",
  },
  support: {
    number: "05",
    title: "Supporting Information",
    description: "Data sources, provenance and how the forecasting pipeline is organized.",
  },
};

export default function FeatureDetailPage({ route, adapter, onNavigate }: FeatureDetailPageProps) {
  const detail = details[route];
  const isExplainability = route === "explainability";
  const params = new URLSearchParams(window.location.search);

  return (
    <main className={isExplainability ? "feature-detail feature-detail--explainability" : "feature-detail"} aria-labelledby="feature-detail-title">
      <div className="feature-detail-backdrop" aria-hidden="true" />

      <header className="feature-detail-heading">
        <RouteLink to="home" onNavigate={onNavigate} className="detail-back-link">
          <span aria-hidden="true">←</span> Main page
        </RouteLink>
        {!isExplainability && <p className="detail-kicker">FEATURE {detail.number} / 05</p>}
        <h1 id="feature-detail-title" tabIndex={-1}>{detail.title}</h1>
        <p className="detail-description">{detail.description}</p>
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

    </main>
  );
}
