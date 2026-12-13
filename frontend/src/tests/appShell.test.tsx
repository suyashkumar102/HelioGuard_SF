import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../app/App";
import { readRoute, routePath } from "../app/routes";

vi.mock("../legacy/legacyApp.js", () => ({ mountLegacyLanding: () => () => {} }));

afterEach(() => {
  window.history.replaceState(null, "", "/");
  document.body.classList.remove("in-features");
});

describe("HelioGuard page routing", () => {
  it("maps direct paths to routes and falls back to the landing page", () => {
    expect(readRoute("/")).toBe("home");
    expect(readRoute("/live/")).toBe("live");
    expect(readRoute("/explainability")).toBe("explainability");
    expect(readRoute("/replay")).toBe("replay");
    expect(readRoute("/verification")).toBe("verification");
    expect(readRoute("/support")).toBe("support");
    expect(readRoute("/unknown")).toBe("home");
    expect(routePath("home")).toBe("/");
    expect(routePath("live")).toBe("/live");
  });

  it("renders the original landing shell without mounting the Live dashboard", () => {
    render(<App />);
    expect(screen.getByRole("navigation", { name: "HelioGuard navigation" })).toBeInTheDocument();
    expect(screen.getByRole("banner")).toBeInTheDocument();
    expect(document.querySelectorAll(".cursor-dot, .cursor-ring")).toHaveLength(2);
    expect(document.querySelectorAll(".feature-scene")).toHaveLength(5);
    expect(screen.getByRole("link", { name: "Open Live NOAA monitoring" })).toHaveAttribute("href", "/live");
    expect(screen.getByRole("link", { name: "Explore a real forecast" })).toHaveAttribute("href", "/replay");
    expect(screen.getByRole("link", { name: "See study results" })).toHaveAttribute("href", "/verification");
    expect(screen.getByRole("link", { name: "Open Explainable AI Predictions" })).toHaveAttribute("href", "/explainability");
    expect(screen.queryByText("EVENT PROBABILITY")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Live solar monitoring" })).not.toBeInTheDocument();
  });

  it("navigates from the Live feature card and returns via browser history", async () => {
    render(<App />);
    fireEvent.click(screen.getByRole("link", { name: "Open Live NOAA monitoring" }));
    expect(window.location.pathname).toBe("/live");
    expect(await screen.findByRole("heading", { name: "Know the Sun, 24 hours ahead" })).toBeInTheDocument();
    expect(screen.getByText("SYNTHETIC FIXTURE")).toBeInTheDocument();
    expect(document.querySelector(".landing-shell")).toHaveAttribute("hidden");
    expect(document.querySelectorAll(".cursor-dot, .cursor-ring")).toHaveLength(2);

    window.history.replaceState(null, "", "/");
    fireEvent(window, new PopStateEvent("popstate"));
    await waitFor(() => expect(screen.getByRole("banner")).toBeInTheDocument());
    expect(document.querySelectorAll(".feature-scene")).toHaveLength(5);
  });

  it.each([
    ["/explainability", "Understand the flare forecast"],
    ["/replay", "Historical Forecast Replay"],
    ["/verification", "Forecast Verification & Model Performance"],
    ["/support", "Supporting Information"],
  ])("opens the detail route %s", async (path, title) => {
    window.history.replaceState(null, "", path);
    render(<App />);
    expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
    if (path === "/replay") {
      expect(await screen.findByRole("slider", { name: /Select historical cursor timestamp/ })).toBeInTheDocument();
      expect(screen.getByText("SYNTHETIC FIXTURE")).toBeInTheDocument();
    } else if (path === "/explainability") {
      expect(await screen.findByText("Synthetic fixture")).toBeInTheDocument();
      expect(screen.getByRole("heading", { name: "What moved the model score" })).toBeInTheDocument();
    } else if (path === "/verification") {
      expect(await screen.findByText("SYNTHETIC FIXTURE")).toBeInTheDocument();
      expect((await screen.findAllByText(/Development evidence/)).length).toBeGreaterThan(0);
    } else {
      expect(screen.getByRole("link", { name: "NOAA X-ray flux archive" })).toHaveAttribute("href", expect.stringContaining("noaa.gov"));
      expect(screen.getByText(/missed all four/)).toBeInTheDocument();
    }
    const backdrop = document.querySelector(".feature-detail-backdrop");
    if (path === "/explainability") expect(backdrop).toBeNull();
    else expect(backdrop).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByRole("link", { name: /main page/i })).toHaveAttribute("href", "/");
    expect(document.querySelector(".landing-shell")).toBeNull();
  });
});
