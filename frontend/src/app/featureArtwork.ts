import type { DetailRoute } from "./routes";
import forecastSmall from "../../assets/features/forecast-1280.webp";
import forecastLarge from "../../assets/features/forecast-1920.webp";
import explainSmall from "../../assets/features/why-1280.webp";
import explainLarge from "../../assets/features/why-1920.webp";
import replaySmall from "../../assets/features/sources-1280.webp";
import replayLarge from "../../assets/features/sources-1920.webp";
import verificationSmall from "../../assets/features/how-1280.webp";
import verificationLarge from "../../assets/features/how-1920.webp";
import supportSmall from "../../assets/features/supporting-1280.webp";
import supportLarge from "../../assets/features/supporting-1920.webp";

interface FeatureArtwork {
  small: string;
  large: string;
  caption: string;
}

export const featureArtwork: Record<DetailRoute, FeatureArtwork> = {
  live: { small: forecastSmall, large: forecastLarge, caption: "Solar Dynamics Observatory · NASA" },
  explainability: { small: explainSmall, large: explainLarge, caption: "Andromeda · NASA / ESA / Hubble" },
  replay: { small: replaySmall, large: replayLarge, caption: "Hubble deployment, STS-31 · NASA" },
  verification: { small: verificationSmall, large: verificationLarge, caption: "Butterfly Nebula · NASA / ESA / Hubble" },
  support: { small: supportSmall, large: supportLarge, caption: "Spacecraft above Earth · illustration" },
};
