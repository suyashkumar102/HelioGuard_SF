import { createRoot } from "react-dom/client";
import App from "./app/App";
import "./styles.css";
import "./app-shell.css";
import "./features/detail/guidance.css";
import "./app/landingArtwork.css";

createRoot(document.getElementById("root")!).render(<App />);
