import { describe, expect, it, vi } from "vitest";
import { fixtureAdapter, getFixture } from "../../api/fixtures";
import { latestForecastSchema, replaySchema, verificationResponseSchema } from "../../api/types/contracts";
import { parseContract, ContractError } from "../../api/parser";
import { createHttpAdapter, UnsupportedEndpointError } from "../../api/http";

describe("HG-U01 fixture adapter", () => {
  it("parses the available forecast fixture", async () => {
    const latest = await fixtureAdapter.getLatest();
    expect(latest.schema_version).toBe("0");
    expect(latest.forecast?.probability).toBe(0.25);
  });

  it("distinguishes no forecast from unavailable and zero probabilities", async () => {
    const noForecast = parseContract(latestForecastSchema, getFixture("latest_no_forecast"), "No forecast fixture");
    const zero = parseContract(latestForecastSchema, getFixture("latest_valid_zero"), "Zero fixture");
    const unavailable = parseContract(latestForecastSchema, getFixture("latest_unavailable"), "Unavailable fixture");

    expect(noForecast.forecast).toBeNull();
    expect(noForecast.empty_reason).toBe("no_forecast");
    expect(zero.forecast?.probability).toBe(0);
    expect(unavailable.forecast?.availability).toBe("unavailable");
    expect(unavailable.forecast?.probability).toBeNull();
  });

  it("parses replay and verification fixture responses", async () => {
    const replay = await fixtureAdapter.getReplay("fixture-live-01", "2020-01-01T12:00:20Z", "as_issued");
    expect(replay.view).toBe("as_issued");
    expect(replay.outcomes).toEqual([]);

    const verification = await fixtureAdapter.getVerification("fixture-evidence-run");
    expect(verification.verification.claim_state).toBe("development");
  });

  it("accepts schema 0 and rejects incompatible or malformed data", () => {
    const base = getFixture("latest_available") as Record<string, unknown>;
    expect(parseContract(latestForecastSchema, base, "Fixture")).toBeDefined();
    expect(() => parseContract(latestForecastSchema, { ...base, schema_version: "1" }, "Fixture")).toThrow(ContractError);
    expect(() => parseContract(latestForecastSchema, { schema_version: "0", forecast: {} }, "Malformed")).toThrow(ContractError);
  });

  it("rejects fixture replay bodies before maturity when outcomes are not visible", async () => {
    const replay = parseContract(replaySchema, getFixture("replay_scored_before_maturity"), "Before maturity");
    expect(replay.view).toBe("scored");
    expect(replay.outcomes).toEqual([]);
  });

  it("parses the synthetic verification response", () => {
    expect(parseContract(verificationResponseSchema, getFixture("verification_response"), "Verification")).toBeDefined();
  });
});

describe("HG-U01 HTTP adapter", () => {
  it("parses a versioned foundation latest response", async () => {
    const adapter = createHttpAdapter("http://example.test");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(getFixture("latest_available")), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    })));
    const result = await adapter.getLatest(new AbortController().signal);
    expect(result.forecast?.probability).toBe(0.25);
    vi.unstubAllGlobals();
  });

  it("rejects incompatible HTTP schema versions", async () => {
    const adapter = createHttpAdapter("http://example.test");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({
      ...(getFixture("latest_available") as Record<string, unknown>),
      schema_version: "1",
    }), { status: 200 })));
    await expect(adapter.getLatest(new AbortController().signal)).rejects.toBeInstanceOf(ContractError);
    vi.unstubAllGlobals();
  });

  it("handles pending endpoints as unsupported operations", async () => {
    const adapter = createHttpAdapter("http://example.test");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 404 })));
    await expect(adapter.getLatest(new AbortController().signal)).rejects.toBeInstanceOf(UnsupportedEndpointError);
    vi.unstubAllGlobals();
  });

  it("loads a typed pending verification with nullable counts and distinguishes an unknown run", async () => {
    const verified = verificationResponseSchema.parse(getFixture("verification_response"));
    const pending = {
      schema_version: "0",
      verification: {
        ...verified.verification,
        run_id: "known", claim_state: "pending", eligible_count: null, issued_count: null,
        verified_count: null, positive_count: null, methods: {}, reference_method: null,
        reliability_method: null, paired_intervals: null, quiet_summary: null, reliability_bins: [],
      },
    };
    const fetch = vi.fn()
      .mockResolvedValueOnce(Response.json(pending))
      .mockResolvedValueOnce(Response.json({ detail: "unknown forecast run" }, { status: 404 }))
      .mockResolvedValueOnce(Response.json(pending));
    vi.stubGlobal("fetch", fetch);
    try {
      const adapter = createHttpAdapter();
      const signal = new AbortController().signal;
      expect(await adapter.getVerification("known", signal)).toEqual(pending);
      expect(fetch.mock.calls[0][0]).toBe("/api/v1/verification/known");
      await expect(adapter.getVerification("unknown", signal)).rejects.toThrow("Unknown forecast run");
      await expect(adapter.getVerification("different", signal)).rejects.toThrow("Verification run does not match");
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("loads all bounded observation pages over the same-origin adapter", async () => {
    const { items } = await fixtureAdapter.getObservations();
    const fetch = vi.fn()
      .mockResolvedValueOnce(Response.json({ schema_version: "0", items: [items[0]], next_cursor: "page two" }))
      .mockResolvedValueOnce(Response.json({ schema_version: "0", items: [items[1]], next_cursor: null }));
    vi.stubGlobal("fetch", fetch);
    try {
      const result = await createHttpAdapter().getObservations("2020-01-01T11:00:00Z", "2020-01-01T12:00:00Z",
                                                              new AbortController().signal);
      expect(result.items).toEqual(items.slice(0, 2));
      expect(fetch.mock.calls[1][0]).toContain("cursor=page+two");
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("fixture and HTTP adapters return the same latest response shape", async () => {
    const fixture = await fixtureAdapter.getLatest();
    const adapter = createHttpAdapter("http://example.test");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(getFixture("latest_available")), { status: 200 })));
    const http = await adapter.getLatest(new AbortController().signal);
    expect(Object.keys(fixture).sort()).toEqual(Object.keys(http).sort());
    vi.unstubAllGlobals();
  });
});
