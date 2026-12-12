import { createHttpAdapter, type HttpAdapter } from "./http";
import { fixtureAdapter, type FixtureAdapter } from "./fixtures";

export type ApiAdapter = FixtureAdapter | HttpAdapter;

export type AdapterMode = "fixture" | "http";

export function getConfiguredAdapter(): ApiAdapter {
  const mode = (import.meta.env.VITE_HELIOGUARD_DATA_MODE ?? "http").toLowerCase();
  if (mode === "http") {
    return createHttpAdapter(import.meta.env.VITE_HELIOGUARD_API_URL ?? "");
  }
  if (mode === "fixture") return fixtureAdapter;
  throw new Error("VITE_HELIOGUARD_DATA_MODE must be http or fixture");
}
