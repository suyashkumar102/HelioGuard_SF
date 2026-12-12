import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

// JSDOM has no WebGL context. The browser smoke test uses the real Cesium renderer.
vi.mock("../features/replay/daylightGlobe", () => ({
  nightPolygon: vi.fn(() => "0,180 0,90 360,90 360,180"),
  createDaylightGlobe: vi.fn(async () => ({
    setTime: vi.fn(),
    resetView: vi.fn(),
    destroy: vi.fn(),
  })),
}));

afterEach(() => cleanup());

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  }),
});
