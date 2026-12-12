import type { Observation } from "../../api/types/contracts";

export interface PlotPoint {
  observation: Observation;
  time: number;
  logFlux: number;
}

export interface PlotSegment {
  points: PlotPoint[];
}

export function selectObservationRevisions(observations: Observation[], cutoff = Infinity): Observation[] {
  const selected = new Map<string, Observation>();
  for (const observation of observations) {
    const sample = Date.parse(observation.sample_at_utc);
    const end = Date.parse(observation.bucket_end_utc);
    const available = Date.parse(observation.available_at_utc);
    if (!Number.isFinite(sample) || !(sample < end && end <= cutoff && available <= cutoff)) continue;
    const key = JSON.stringify([observation.product_id, observation.satellite_id, observation.band, sample]);
    const previous = selected.get(key);
    if (!previous || observation.revision > previous.revision
        || (observation.revision === previous.revision && available > Date.parse(previous.available_at_utc))) {
      selected.set(key, observation);
    }
  }
  return [...selected.values()].sort((a, b) => Date.parse(a.sample_at_utc) - Date.parse(b.sample_at_utc));
}

export function isUsableFlux(row: Observation): row is Observation & { flux_w_m2: number } {
  return row.quality_flags.length === 0 && row.flux_w_m2 !== null
    && Number.isFinite(row.flux_w_m2) && row.flux_w_m2 > 0;
}

export function validBandPoints(observations: Observation[], band: "xrs_a" | "xrs_b"): PlotPoint[] {
  return selectObservationRevisions(observations)
    .filter(isUsableFlux)
    .filter((observation) => observation.band === band)
    .map((observation) => ({
      observation,
      time: Date.parse(observation.sample_at_utc),
      logFlux: Math.log10(observation.flux_w_m2),
    }));
}

export function splitAtMissingIntervals(points: PlotPoint[]): PlotSegment[] {
  if (points.length === 0) return [];
  const segments: PlotSegment[] = [{ points: [points[0]] }];

  for (let index = 1; index < points.length; index += 1) {
    const previous = points[index - 1];
    const current = points[index];
    const previousBucket = Date.parse(previous.observation.bucket_end_utc)
      - Date.parse(previous.observation.sample_at_utc);
    const currentBucket = Date.parse(current.observation.bucket_end_utc)
      - Date.parse(current.observation.sample_at_utc);
    const bucketDuration = Math.max(previousBucket, currentBucket);
    const sampleGap = current.time - previous.time;
    const hasMissingBuckets = bucketDuration > 0 && sampleGap > bucketDuration * 1.5;

    if (hasMissingBuckets || sourceKey(previous.observation) !== sourceKey(current.observation)) {
      segments.push({ points: [current] });
    } else {
      segments[segments.length - 1].points.push(current);
    }
  }

  return segments;
}

export function sourceSwitches(observations: Observation[]): number[] {
  const slots = new Map<number, Set<string>>();
  for (const row of selectObservationRevisions(observations)) {
    const time = Date.parse(row.sample_at_utc);
    const sources = slots.get(time) ?? new Set<string>();
    sources.add(sourceKey(row));
    slots.set(time, sources);
  }
  const switches: number[] = [];
  let previous: string | undefined;
  for (const [time, sources] of slots) {
    const current = JSON.stringify([...sources].sort());
    if (previous !== undefined && previous !== current) switches.push(time);
    previous = current;
  }
  return switches;
}

function sourceKey(row: Observation): string {
  return JSON.stringify([row.product_id, row.satellite_id]);
}
