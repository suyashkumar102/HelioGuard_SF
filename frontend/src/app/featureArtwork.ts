import type { DetailRoute } from "./routes";
import forecastSmall from "../../assets/features/forecast-1280.webp";
import forecastLarge from "../../assets/features/forecast-1920.webp";
import explainSmall from "../../assets/detail/explainability-768.jpg";
import explainLarge from "../../assets/detail/explainability-1536.jpg";
import replaySmall from "../../assets/features/sources-1280.webp";
import replayLarge from "../../assets/features/sources-1920.webp";
import verificationSmall from "../../assets/features/how-1280.webp";
import verificationLarge from "../../assets/features/how-1920.webp";
import supportSmall from "../../assets/detail/support-768.jpg";
import supportLarge from "../../assets/detail/support-1536.jpg";

interface FeatureArtwork {
  small: string;
  large: string;
  caption: string;
}

export const featureArtwork: Record<DetailRoute, FeatureArtwork> = {
  live: { small: forecastSmall, large: forecastLarge, caption: "Solar Dynamics Observatory · NASA" },
  explainability: { small: explainSmall, large: explainLarge, caption: "Sunspots and magnetic field lines · generated illustration" },
  replay: { small: replaySmall, large: replayLarge, caption: "Hubble deployment, STS-31 · NASA" },
  verification: { small: verificationSmall, large: verificationLarge, caption: "Butterfly Nebula · NASA, ESA and the Hubble SM4 ERO Team" },
  support: { small: supportSmall, large: supportLarge, caption: "Weather satellite · generated illustration" },
};
