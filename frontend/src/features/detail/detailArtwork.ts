import type { DetailRoute } from "../../app/routes";
import liveSmall from "../../../assets/detail/live-768.jpg";
import liveLarge from "../../../assets/detail/live-1536.jpg";
import explainabilitySmall from "../../../assets/detail/explainability-768.jpg";
import explainabilityLarge from "../../../assets/detail/explainability-1536.jpg";
import replaySmall from "../../../assets/detail/replay-768.jpg";
import replayLarge from "../../../assets/detail/replay-1536.jpg";
import verificationSmall from "../../../assets/detail/verification-768.jpg";
import verificationLarge from "../../../assets/detail/verification-1536.jpg";
import supportSmall from "../../../assets/detail/support-768.jpg";
import supportLarge from "../../../assets/detail/support-1536.jpg";

interface DetailArtwork {
  small: string;
  large: string;
  caption: string;
}

export const detailArtwork: Record<DetailRoute, DetailArtwork> = {
  live: { small: liveSmall, large: liveLarge, caption: "Solar prominence · generated illustration" },
  explainability: { small: explainabilitySmall, large: explainabilityLarge, caption: "Sunspots and magnetic field lines · generated illustration" },
  replay: { small: replaySmall, large: replayLarge, caption: "Earth at the day-night boundary · generated illustration" },
  verification: { small: verificationSmall, large: verificationLarge, caption: "Radio observatory · generated illustration" },
  support: { small: supportSmall, large: supportLarge, caption: "Weather satellite · generated illustration" },
};
