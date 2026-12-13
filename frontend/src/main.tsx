import { createRoot } from "react-dom/client";
import App from "./app/App";
import "@fontsource-variable/inter/index.css";
import "./styles.css";
import "./app-shell.css";
import "./features/detail/guidance.css";
import "./app/landingArtwork.css";
import "./app/observatory.css";

createRoot(document.getElementById("root")!).render(<App />);
