import { z } from "zod";

const warningFold = z.object({
  hits: z.number(), events: z.number(), misses: z.number(), episode_precision: z.number().nullable(),
  false_episodes: z.number(), warning_hours: z.number(), lead_minutes: z.number().nullable(), unresolved: z.number(),
});

export const warningPreviewSchema = z.object({
  report: z.object({
    scope: z.literal("research_preview"), policy_count: z.number(),
    scenarios: z.record(z.string().regex(/^0\.\d\d\/\d+\/\d+\/[01]$/), z.record(z.string(), warningFold)),
    december_expiry: z.object({
      onset_utc: z.string(), renewal: z.record(z.string(), z.array(z.object({
        confirmed_utc: z.string(), expires_utc: z.string(), covers_onset: z.boolean(),
      }))),
    }),
  }).nullable(),
});
export type WarningPreviewResponse = z.infer<typeof warningPreviewSchema>;

export const caseBriefingSchema = z.object({
  forecast_id: z.string(), intent: z.string(), source: z.literal("local_rules"),
  facts: z.array(z.string()), caveats: z.array(z.string()),
});
export type CaseBriefingResponse = z.infer<typeof caseBriefingSchema>;

export const envelopeSchema = z.object({
  schema_version: z.literal("0"),
});

const qualitySchema = z.object({
  state: z.enum(["normal", "degraded", "unavailable"]),
  latest_sample_at_utc: z.string().nullable(),
  latest_age_minutes: z.number().nullable().optional(),
  coverage_by_band: z.object({
    xrs_a: z.number().nullable(),
    xrs_b: z.number().nullable(),
  }),
});

const explanationSchema = z.object({
  scale: z.enum(["log_odds", "raw_margin"]),
  base_value: z.number(),
  output_value: z.number(),
  contributions: z.array(z.object({
    feature_group: z.string(),
    value: z.number(),
    display_value: z.number().nullable().optional(),
    display_unit: z.string().nullable().optional(),
  })),
});

const unitFraction = z.number().min(0).max(1);
export const uploadForecastSchema = z.object({
  scope: z.literal("historical_upload"),
  target_id: z.literal("goes_m1_onset_24h"),
  issued_at_utc: z.string(),
  horizon_end_utc: z.string(),
  window_start_utc: z.string(),
  window_end_utc: z.string(),
  assumed_lag_minutes: z.number(),
  model_id: z.string(),
  model_fit_complete_at_utc: z.string().optional(),
  manifest_sha256: z.string(),
  quality: z.enum(["normal", "degraded", "unavailable"]),
  reasons: z.array(z.string()),
  coverage_72h: z.object({ xrs_a: unitFraction, xrs_b: unitFraction }),
  latest_xrs_b_at_utc: z.string().nullable(),
  latest_xrs_b_flux: z.number().nullable(),
  peak_xrs_b_24h: z.number().nullable(),
  probability: unitFraction.nullable(),
  explanation: explanationSchema.nullable(),
  applicability: z.object({ outside_training_p01_p99: z.array(z.string()) }).optional(),
  files: z.array(z.object({
    name: z.string(), sha256: z.string(), start_utc: z.string(), end_utc: z.string(),
  })),
});
export type UploadForecast = z.infer<typeof uploadForecastSchema>;

const researchRiskSchema = z.object({
  level: z.enum(["low", "moderate", "elevated", "high", "very_high", "unavailable"]),
  lower: z.number().nullable(), upper: z.number().nullable(),
  previous_probability: z.number().nullable(), previous_issued_at_utc: z.string().nullable(),
  change_pp: z.number().nullable(),
  largest_driver_change: z.object({ feature_group: z.string(), change: z.number() }).nullable(),
  trend: z.enum(["increasing", "decreasing", "stable", "unavailable"]),
});
export type ResearchRisk = z.infer<typeof researchRiskSchema>;

const researchAdvisorySchema = z.object({
  event_key: z.string(), forecast_id: z.string(), title: z.string(), severity: z.string(), reason: z.string(),
  issued_at_utc: z.string(), probability: z.number().nullable(),
  forecast_start_utc: z.string(), forecast_end_utc: z.string(),
  risk_level: researchRiskSchema.shape.level, observation_quality: z.string().nullable(),
  snapshot_id: z.string().nullable(), resolved_at_utc: z.string().nullable(),
  status: z.enum(["active", "resolved", "verified"]),
});
export type ResearchAdvisory = z.infer<typeof researchAdvisorySchema>;

const policyEpisodeSchema = z.object({ episode_id: z.string(), start_utc: z.string(), end_utc: z.string() });
const policyLaneSchema = z.object({
  episodes: z.array(policyEpisodeSchema), active_at_issue: policyEpisodeSchema.nullable(),
  covered_hours: z.number().int(), cooldown_suppressed_hours: z.number().int(),
});
export type PolicyLane = z.infer<typeof policyLaneSchema>;
export const casePolicySchema = envelopeSchema.extend({
  forecast_id: z.string(), issue_at_utc: z.string(), lookback_start_utc: z.string(),
  issued_hours: z.number().int(), scored_hours: z.number().int(),
  lanes: z.object({ fixed: policyLaneSchema, renew: policyLaneSchema }),
});
export type CasePolicy = z.infer<typeof casePolicySchema>;

export const forecastSchema = z.object({
  forecast_id: z.string(),
  run_id: z.string(),
  mode: z.enum(["live", "hindcast", "illustration"]),
  issue_id: z.string(),
  target_id: z.string(),
  nominal_issue_at_utc: z.string(),
  issued_at_utc: z.string(),
  input_cutoff_utc: z.string(),
  horizon_end_utc: z.string(),
  snapshot_id: z.string().nullable(),
  bundle_id: z.string().nullable(),
  policy_id: z.string().nullable(),
  availability: z.enum(["available", "degraded", "unavailable"]),
  reason: z.string().nullable(),
  quality: qualitySchema.nullable(),
  probability: z.number().min(0).max(1).nullable(),
  calibration_state: z.enum(["validated", "identity"]).nullable(),
  baseline: z.object({
    method: z.string(),
    probability: z.number().min(0).max(1),
  }).nullable(),
  explanation: explanationSchema.nullable(),
  risk_level: z.enum(["low", "moderate", "high", "critical"]).nullable(),
  applicability: z.object({
    scope: z.enum(["standard", "hindcast_only", "experimental_live"]),
    imputed_features: z.array(z.string()),
    outside_training_p01_p99: z.array(z.string()),
  }).optional(),
  experimental_compatibility_sha256: z.string().nullable().optional(),
});

const labFeature = z.object({
  name: z.string(), label: z.string(), meaning: z.string(), group: z.string(), window_minutes: z.number(),
  unit: z.enum(["count", "log10 W/m2"]), value: z.number(), standardized_value: z.number(),
  contribution: z.number(), reference_low: z.number(), reference_high: z.number(), outside_reference: z.boolean(),
});
export type LabFeature = z.infer<typeof labFeature>;
const labDetail = z.object({
  features: z.array(labFeature), groups: z.array(z.object({ feature_group: z.string(), value: z.number() })),
  starting_score: z.number(), raw_score: z.number(), uncalibrated_probability: z.number(),
  probability: z.number(), calibration_slope: z.number(), calibration_intercept: z.number(),
  input_channels: z.array(z.string()), probability_parity_error: z.number(),
  scenario_support: z.number(), scenario_unavailable_reason: z.string().nullable(),
  research_threshold: z.number(), snapshot_id: z.string(), manifest_sha256: z.string(), compatibility_sha256: z.string(),
  scenarios: z.array(z.object({
    id: z.string(), observed_at_utc: z.string(), label: z.string(), probability: z.number(),
    change_pp: z.number(), risk: researchRiskSchema, crosses_research_threshold: z.boolean(),
    features: z.array(labFeature),
  })),
  evolution: z.object({
    issued_at_utc: z.string(), probability: z.number(), probability_delta_pp: z.number(),
    raw_score: z.number(), risk: researchRiskSchema, quality: z.string().nullable(),
    changes: z.array(z.object({ name: z.string(), label: z.string(), previous_value: z.number(),
      value: z.number(), change: z.number() })),
  }).nullable(),
});
export type LabDetail = z.infer<typeof labDetail>;
export const forecastLabSchema = envelopeSchema.extend({
  forecast: forecastSchema.nullable(), risk: researchRiskSchema.nullable(),
  choices: z.array(z.object({ forecast_id: z.string(), issued_at_utc: z.string(), probability: z.number().nullable() })),
  detail: labDetail.nullable(), advisories: z.array(researchAdvisorySchema), unavailable_reason: z.string().nullable(),
});
export type ForecastLab = z.infer<typeof forecastLabSchema>;

export const latestForecastSchema = envelopeSchema.extend({
  risk: researchRiskSchema.optional(),
  forecast: forecastSchema.nullable(),
  empty_reason: z.enum(["no_forecast"]).nullable(),
});

export const observationSchema = z.object({
  product_id: z.string(),
  satellite_id: z.string(),
  band: z.enum(["xrs_a", "xrs_b"]),
  sample_at_utc: z.string(),
  bucket_end_utc: z.string(),
  available_at_utc: z.string(),
  availability_basis: z.enum(["observed", "reconstructed"]),
  revision: z.number().int().nonnegative(),
  flux_w_m2: z.number().nullable(),
  quality_flags: z.array(z.string()),
  raw_ref: z.string(),
  first_seen_at_utc: z.string().nullable().optional(),
  published_at_utc: z.string().nullable().optional(),
});

export const observationsSchema = envelopeSchema.extend({
  items: z.array(observationSchema),
  next_cursor: z.string().nullable(),
});

export const advisorySchema = z.object({
  advisory_id: z.string(),
  forecast_id: z.string(),
  episode_id: z.string(),
  policy_id: z.string(),
  triggered_at_utc: z.string(),
  state: z.enum(["recorded", "suppressed"]),
  reason: z.string().nullable(),
});

export const outcomeSchema = z.object({
  forecast_id: z.string(),
  outcome_revision: z.string(),
  verified_at_utc: z.string(),
  label: z.object({
    issue_id: z.string(),
    target_id: z.string(),
    label_version: z.string(),
    horizon_end_utc: z.string(),
    state: z.enum(["pending", "verified", "unverifiable"]),
    mature_at_utc: z.string().nullable(),
    y: z.union([z.literal(0), z.literal(1)]).nullable(),
    event_ids: z.array(z.string()),
    reason: z.string().nullable(),
  }),
});

export const caseSchema = envelopeSchema.extend({
  risk: researchRiskSchema.optional(),
  slug: z.string(),
  forecast: forecastSchema.extend({ mode: z.literal("hindcast"), probability: z.number().min(0).max(1) }),
  persistence_probability: z.number().min(0).max(1),
  threshold: z.number().min(0).max(1),
  review_at_utc: z.string().datetime(),
  observations: z.array(observationSchema),
  result: z.object({
    outcome: outcomeSchema,
    event: z.object({
      event_id: z.string(),
      onset_at_utc: z.string().datetime(),
      reported_class: z.string(),
      available_at_utc: z.string().datetime(),
      raw_ref: z.string(),
    }),
  }).nullable(),
});

export type ForecastCase = z.infer<typeof caseSchema>;

export const replaySchema = envelopeSchema.extend({
  risk_by_forecast: z.record(z.string(), researchRiskSchema).optional(),
  run_id: z.string(),
  replay_kind: z.enum(["archive", "hindcast", "illustration"]),
  as_of_utc: z.string(),
  view: z.enum(["as_issued", "scored"]),
  observations: z.array(observationSchema),
  forecasts: z.array(forecastSchema),
  advisories: z.array(advisorySchema),
  outcomes: z.array(outcomeSchema),
});

export const liveHistorySchema = envelopeSchema.extend({
  risk_by_forecast: z.record(z.string(), researchRiskSchema).optional(),
  research_advisories: z.array(researchAdvisorySchema).optional(),
  run_id: z.string(),
  forecasts: z.array(forecastSchema),
  outcomes: z.array(outcomeSchema),
});

export const verificationSchema = z.object({
  run_id: z.string(),
  target_id: z.string(),
  split_id: z.string(),
  claim_state: z.enum(["pending", "development", "frozen_test"]),
  study: z.object({
    scope: z.literal("retrospective"),
    model: z.string(),
    calibration: z.string(),
    quiet_proxy_hours: z.number().positive(),
    target: z.string(),
    audit_start_utc: z.string().datetime(),
    audit_stop_utc: z.string().datetime(),
    distinct_onsets: z.number().int().nonnegative(),
    threshold: z.number().min(0).max(1),
  }).optional(),
  eligible_count: z.number().int().nonnegative().nullable(),
  issued_count: z.number().int().nonnegative().nullable(),
  verified_count: z.number().int().nonnegative().nullable(),
  positive_count: z.number().int().nonnegative().nullable(),
  reference_method: z.string().nullable(),
  reliability_method: z.string().nullable(),
  methods: z.record(z.string(), z.object({
    support_count: z.number().int(),
    brier_score: z.number().nullable(),
    brier_skill_vs_reference: z.number().nullable(),
    log_loss: z.number().nullable(),
    average_precision: z.number().nullable(),
    true_skill_statistic: z.number().nullable(),
    precision: z.number().nullable(),
    recall: z.number().nullable(),
    false_positive_rate: z.number().nullable(),
    false_alarm_ratio: z.number().nullable(),
  })),
  paired_intervals: z.array(z.object({
    metric: z.string(),
    method: z.string(),
    reference_method: z.string(),
    estimate: z.number(),
    lower: z.number(),
    upper: z.number(),
    confidence_level: z.number(),
    resampling_id: z.string(),
  })).nullable(),
  quiet_summary: z.object({
    eligible_issue_count: z.number().int(),
    distinct_onsets: z.number().int(),
    detected_onsets: z.number().int(),
    missed_onsets: z.number().int(),
    warning_count: z.number().int(),
    false_warning_count: z.number().int(),
    covered_quiet_days: z.number(),
    median_lead_hours: z.number().nullable(),
  }).nullable(),
  reliability_bins: z.array(z.object({
    lower: z.number(),
    upper: z.number(),
    n: z.number().int(),
    mean_probability: z.number().nullable(),
    observed_rate: z.number().nullable(),
    week_count: z.number().int().nonnegative().optional(),
    observed_rate_interval: z.tuple([z.number().min(0).max(1), z.number().min(0).max(1)]).nullable().optional(),
  })),
});

export const verificationResponseSchema = envelopeSchema.extend({
  verification: verificationSchema,
});

export type LatestForecast = z.infer<typeof latestForecastSchema>;
export type Observations = z.infer<typeof observationsSchema>;
export type Replay = z.infer<typeof replaySchema>;
export type LiveHistory = z.infer<typeof liveHistorySchema>;
export type Verification = z.infer<typeof verificationResponseSchema>;
export type ForecastRecord = z.infer<typeof forecastSchema>;
export type Observation = z.infer<typeof observationSchema>;
