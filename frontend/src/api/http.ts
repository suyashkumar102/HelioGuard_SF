import {
  caseSchema,
  forecastLabSchema,
  type ForecastLab,
  casePolicySchema,
  type CasePolicy,
  caseBriefingSchema,
  type CaseBriefingResponse,
  type ForecastCase,
  latestForecastSchema,
  liveHistorySchema,
  observationsSchema,
  replaySchema,
  uploadForecastSchema,
  verificationResponseSchema,
  warningPreviewSchema,
  type WarningPreviewResponse,
  type LatestForecast,
  type LiveHistory,
  type Observations,
  type Replay,
  type UploadForecast,
  type Verification,
} from "./types/contracts";
import { parseContract } from "./parser";

export class UnsupportedEndpointError extends Error {
  constructor(endpoint: string) {
    super(`${endpoint} is pending implementation in the FastAPI service`);
    this.name = "UnsupportedEndpointError";
  }
}

export class HttpAdapterError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "HttpAdapterError";
  }
}

async function readJson(response: Response, signal: AbortSignal): Promise<unknown> {
  if (signal.aborted) throw new DOMException("Request aborted", "AbortError");
  if (response.status === 404) {
    const body = await response.json().catch(() => null);
    if (body?.detail === "unknown forecast run" || body?.detail === "unknown replay run") {
      throw new HttpAdapterError(body.detail === "unknown replay run" ? "Unknown replay run" : "Unknown forecast run");
    }
    throw new UnsupportedEndpointError(response.url);
  }
  if (!response.ok) throw new HttpAdapterError(`HTTP ${response.status}`);
  return response.json();
}

export interface HttpAdapter {
  mode: "http";
  getCase(slug: string, signal: AbortSignal, reviewAt?: string): Promise<ForecastCase>;
  getCasePolicy?(slug: string, cut: number, confirmation: number, cooldown: number, signal: AbortSignal): Promise<CasePolicy>;
  getCaseBriefing(slug: string, intent: string, signal: AbortSignal): Promise<CaseBriefingResponse>;
  getForecastLab?(forecastId: string | null, signal: AbortSignal): Promise<ForecastLab>;
  getLatest(signal: AbortSignal): Promise<LatestForecast>;
  getLiveHistory(runId: string, signal: AbortSignal): Promise<LiveHistory>;
  getObservations(start: string, end: string, signal: AbortSignal): Promise<Observations>;
  scoreUploadedForecast(files: readonly File[], signal: AbortSignal): Promise<UploadForecast>;
  getReplay(runId: string, asOf: string, view: "as_issued" | "scored", signal: AbortSignal): Promise<Replay>;
  getVerification(runId: string, signal: AbortSignal): Promise<Verification>;
  getWarningPreview(signal: AbortSignal): Promise<WarningPreviewResponse>;
  getFoundationStatus(signal: AbortSignal): Promise<Record<string, unknown>>;
  getInfo(signal: AbortSignal): Promise<Record<string, unknown>>;
}

export function createHttpAdapter(baseUrl = ""): HttpAdapter {
  const base = baseUrl.replace(/\/$/, "");
  return {
    mode: "http",
    async getCase(slug, signal, reviewAt) {
      const query = reviewAt ? "?" + new URLSearchParams({ view: "scored", as_of: reviewAt }) : "";
      const response = await fetch(`${base}/api/v1/cases/${encodeURIComponent(slug)}${query}`, { signal });
      const data = parseContract(caseSchema, await readJson(response, signal), "Historical case");
      const { forecast, result } = data;
      const cutoff = Date.parse(forecast.input_cutoff_utc);
      if (slug !== data.slug || !Number.isFinite(cutoff) || cutoff > Date.parse(forecast.issued_at_utc)
        || data.observations.some(row => !(Date.parse(row.available_at_utc) <= cutoff && Date.parse(row.bucket_end_utc) <= cutoff))
        || (result && (!reviewAt || result.outcome.forecast_id !== forecast.forecast_id
          || result.outcome.label.state !== "verified" || !result.outcome.label.event_ids.includes(result.event.event_id)
          || !result.outcome.label.mature_at_utc
          || ![result.outcome.verified_at_utc, result.outcome.label.mature_at_utc, result.event.available_at_utc, data.review_at_utc]
            .every(t => Date.parse(t) <= Date.parse(reviewAt))))) {
        throw new HttpAdapterError("Inconsistent replay evidence");
      }
      return data;
    },
    async getCaseBriefing(slug, intent, signal) {
      const query = new URLSearchParams({ intent });
      const response = await fetch(`${base}/api/v1/cases/${encodeURIComponent(slug)}/briefing?${query}`, { signal });
      return parseContract(caseBriefingSchema, await readJson(response, signal), "Historical briefing");
    },
    async getCasePolicy(slug, cut, confirmation, cooldown, signal) {
      const query = new URLSearchParams({ cut: String(cut), confirmation: String(confirmation), cooldown: String(cooldown) });
      const response = await fetch(`${base}/api/v1/cases/${encodeURIComponent(slug)}/research-policy?${query}`, { signal });
      return parseContract(casePolicySchema, await readJson(response, signal), "Historical advisory simulation");
    },
    async getForecastLab(forecastId, signal) {
      const query = forecastId ? "?" + new URLSearchParams({ forecast_id: forecastId }) : "";
      const response = await fetch(base + "/api/v1/forecast-lab" + query, { signal });
      return parseContract(forecastLabSchema, await readJson(response, signal), "Forecast intelligence");
    },
    async getLatest(signal) {
      const response = await fetch(`${base}/api/v1/forecasts/latest`, { signal });
      return parseContract(latestForecastSchema, await readJson(response, signal), "Latest forecast response");
    },
    async getLiveHistory(runId, signal) {
      const response = await fetch(`${base}/api/v1/live-history/${encodeURIComponent(runId)}`, { signal });
      const result = parseContract(liveHistorySchema, await readJson(response, signal), "Live forecast history");
      if (result.run_id !== runId || result.forecasts.some(item => item.mode !== "live" || item.run_id !== runId)) {
        throw new HttpAdapterError("Live history is not for the requested run");
      }
      return result;
    },
    async scoreUploadedForecast(files, signal) {
      const form = new FormData();
      files.forEach((file) => form.append("files", file));
      const response = await fetch(`${base}/api/v1/upload-forecast`, { method: "POST", body: form, signal });
      const body = await response.json().catch(() => null);
      if (!response.ok) {
        throw new HttpAdapterError(typeof body?.detail === "string" ? body.detail : `Upload failed (HTTP ${response.status}).`);
      }
      return parseContract(uploadForecastSchema, body, "Uploaded GOES forecast");
    },
    async getWarningPreview(signal) {
      const response = await fetch(`${base}/api/v1/warning-preview`, { signal });
      return parseContract(warningPreviewSchema, await readJson(response, signal), "Warning policy research preview");
    },
    async getObservations(start, end, signal) {
      const params = new URLSearchParams({ start, end });
      const items: Observations["items"] = [];
      const seen = new Set<string>();
      for (let page = 0; page < 32; page += 1) {
        const response = await fetch(`${base}/api/v1/observations?${params}`, { signal });
        const batch = parseContract(observationsSchema, await readJson(response, signal), "Observations response");
        items.push(...batch.items);
        if (batch.next_cursor === null) return { ...batch, items };
        if (seen.has(batch.next_cursor)) throw new HttpAdapterError("Observation pagination cursor repeated");
        seen.add(batch.next_cursor);
        params.set("cursor", batch.next_cursor);
      }
      return { schema_version: "0", items, next_cursor: params.get("cursor") };
    },
    async getReplay(runId, asOf, view, signal) {
      const params = new URLSearchParams({ as_of: asOf, view });
      const response = await fetch(`${base}/api/v1/replays/${encodeURIComponent(runId)}?${params}`, { signal });
      return parseContract(replaySchema, await readJson(response, signal), "Replay response");
    },
    async getVerification(runId, signal) {
      const response = await fetch(`${base}/api/v1/verification/${encodeURIComponent(runId)}`, { signal });
      const result = parseContract(verificationResponseSchema, await readJson(response, signal), "Verification response");
      if (result.verification.run_id !== runId) throw new HttpAdapterError("Verification run does not match the request");
      return result;
    },
    async getFoundationStatus(signal) {
      const response = await fetch(`${base}/api/v1/status`, { signal });
      if (!response.ok) throw new HttpAdapterError(`HTTP ${response.status}`);
      return response.json();
    },
    async getInfo(signal) {
      const response = await fetch(`${base}/api/v1/info`, { signal });
      if (!response.ok) throw new HttpAdapterError(`HTTP ${response.status}`);
      return response.json();
    },
  };
}
