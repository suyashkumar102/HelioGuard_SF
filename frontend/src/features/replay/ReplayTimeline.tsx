import type { Replay } from "../../api/types/contracts";
import { formatUtc } from "../live/LiveView";
import { sourceSwitches, splitAtMissingIntervals, validBandPoints } from "../live/chart";

interface ReplayTimelineProps {
  replay: Replay;
  cursorMs: number;
  rangeStartMs: number;
  rangeEndMs: number;
}

const width = 960;
const height = 390;
const left = 108;
const right = 22;
const plotWidth = width - left - right;
const fluxTop = 26;
const fluxBottom = 128;
const probabilityTop = 166;
const probabilityBottom = 264;
const advisoryY = 311;
const outcomeY = 348;

export default function ReplayTimeline({
  replay,
  cursorMs,
  rangeStartMs,
  rangeEndMs,
}: ReplayTimelineProps) {
  const observations = replay.observations;
  const shortBand = validBandPoints(observations, "xrs_a");
  const longBand = validBandPoints(observations, "xrs_b");
  const fluxLogs = [...shortBand, ...longBand].map((point) => point.logFlux);
  const minLog = fluxLogs.length ? Math.min(-9, Math.floor(Math.min(...fluxLogs))) : -9;
  const maxLog = fluxLogs.length ? Math.max(-3, Math.ceil(Math.max(...fluxLogs))) : -3;
  const allTimes = [
    rangeStartMs,
    ...observations.map((observation) => Date.parse(observation.sample_at_utc)),
    ...replay.forecasts.map((forecast) => Date.parse(forecast.issued_at_utc)),
    ...replay.advisories.map((advisory) => Date.parse(advisory.triggered_at_utc)),
    ...replay.outcomes.map((outcome) => Date.parse(outcome.verified_at_utc)),
  ].filter(Number.isFinite);
  const domainStart = Math.min(...allTimes);
  const domainEnd = Math.max(rangeEndMs, cursorMs, domainStart + 1);
  const x = (time: number) => left + ((time - domainStart) / (domainEnd - domainStart)) * plotWidth;
  const yFlux = (logFlux: number) =>
    fluxTop + ((maxLog - logFlux) / (maxLog - minLog)) * (fluxBottom - fluxTop);
  const yProbability = (probability: number) =>
    probabilityTop + (1 - probability) * (probabilityBottom - probabilityTop);
  const cursorX = x(cursorMs);
  const sourceMarks = sourceSwitches(observations);

  return (
    <section className="replay-timeline-card" aria-labelledby="replay-timeline-title">
      <header className="replay-panel-heading">
        <div>
          <h2 id="replay-timeline-title">Synchronized historical timeline</h2>
          <p>All lanes share the selected UTC cursor. Missing observations remain gaps.</p>
        </div>
        <div className="replay-legend" aria-label="Timeline legend">
          <span><i className="replay-legend-xrs-a" />XRS-A · 0.5–4 Å</span>
          <span><i className="replay-legend-xrs-b" />XRS-B · 1–8 Å</span>
          <span><i className="replay-legend-probability" />Event probability</span>
          <span><i className="replay-legend-baseline" />Named baseline</span>
        </div>
      </header>

      <div className="replay-chart-scroll">
        <svg
          className="replay-chart"
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-labelledby="replay-timeline-title replay-timeline-description"
        >
          <desc id="replay-timeline-description">
            Historical GOES observations, issued forecast probabilities, named baselines, advisories and eligible scored outcomes on a shared UTC timeline. The vertical amber line is the current replay cursor.
          </desc>

          <text x="4" y={fluxTop + 8} className="replay-chart-lane-label">GOES FLUX · W/m²</text>
          <text x="4" y={probabilityTop + 8} className="replay-chart-lane-label">FORECAST</text>
          <text x="4" y={advisoryY + 4} className="replay-chart-lane-label">ADVISORY</text>
          <text x="4" y={outcomeY + 4} className="replay-chart-lane-label">OUTCOME</text>

          {Array.from({ length: maxLog - minLog + 1 }, (_, index) => minLog + index).map((tick) => {
            const y = yFlux(tick);
            return (
              <g key={tick}>
                <line x1={left} x2={width - right} y1={y} y2={y} className="replay-chart-gridline" />
                <text x={left - 8} y={y + 4} textAnchor="end" className="replay-chart-axis">
                  {`10${superscript(tick)}`}
                </text>
              </g>
            );
          })}

          {[0, 0.5, 1].map((tick) => {
            const y = yProbability(tick);
            return (
              <g key={tick}>
                <line x1={left} x2={width - right} y1={y} y2={y} className="replay-chart-gridline" />
                <text x={left - 8} y={y + 4} textAnchor="end" className="replay-chart-axis">
                  {`${Math.round(tick * 100)}%`}
                </text>
              </g>
            );
          })}

          {[fluxBottom, probabilityBottom, advisoryY + 13, outcomeY + 13].map((y) => (
            <line key={y} x1={left} x2={width - right} y1={y} y2={y} className="replay-chart-axis-line" />
          ))}

          {renderBand(shortBand, "#60A5FA", "XRS-A · 0.5–4 Å", x, yFlux)}
          {renderBand(longBand, "#F59E0B", "XRS-B · 1–8 Å", x, yFlux)}

          {sourceMarks.map((time) => (
            <g key={time}>
              <line x1={x(time)} x2={x(time)} y1={fluxTop} y2={fluxBottom} className="replay-source-switch" />
              <title>GOES product or satellite source changed at {formatUtc(new Date(time).toISOString())}</title>
            </g>
          ))}

          {replay.forecasts.map((forecast) => {
            const issuedAt = Date.parse(forecast.issued_at_utc);
            const probability = forecast.availability === "unavailable" ? null : forecast.probability;
            const baseline = forecast.availability === "unavailable" ? null : forecast.baseline?.probability ?? null;
            return (
              <g key={forecast.forecast_id}>
                {probability !== null && probability !== undefined && (
                  <circle cx={x(issuedAt)} cy={yProbability(probability)} r="5" className="replay-probability-point">
                    <title>{`Event probability ${(probability * 100).toLocaleString()}% · issued ${formatUtc(forecast.issued_at_utc)} · ${forecast.mode}`}</title>
                  </circle>
                )}
                {baseline !== null && (
                  <rect
                    x={x(issuedAt) - 4}
                    y={yProbability(baseline) - 4}
                    width="8"
                    height="8"
                    transform={`rotate(45 ${x(issuedAt)} ${yProbability(baseline)})`}
                    className="replay-baseline-point"
                  >
                    <title>{`Baseline ${forecast.baseline?.method ?? "unnamed"} ${(baseline * 100).toLocaleString()}% · issued ${formatUtc(forecast.issued_at_utc)}`}</title>
                  </rect>
                )}
                {forecast.availability === "unavailable" && (
                  <path
                    d={`M ${x(issuedAt) - 5} ${probabilityBottom - 4} l 10 0`}
                    className="replay-unavailable-point"
                  >
                    <title>{`Forecast unavailable · issued ${formatUtc(forecast.issued_at_utc)}`}</title>
                  </path>
                )}
              </g>
            );
          })}

          {replay.advisories.map((advisory) => (
            <g key={advisory.advisory_id}>
              <path
                d={`M ${x(Date.parse(advisory.triggered_at_utc))} ${advisoryY - 7} l 6 12 h -12 z`}
                className={advisory.state === "recorded" ? "replay-advisory-point" : "replay-advisory-point is-suppressed"}
              />
              <title>{`${advisory.state} advisory · ${formatUtc(advisory.triggered_at_utc)}`}</title>
            </g>
          ))}

          {replay.outcomes.map((outcome) => (
            <g key={`${outcome.forecast_id}-${outcome.outcome_revision}`}>
              <circle
                cx={x(Date.parse(outcome.verified_at_utc))}
                cy={outcomeY}
                r="5"
                className="replay-outcome-point"
              />
              <title>{`Server-returned ${outcome.label.state} outcome became visible ${formatUtc(outcome.verified_at_utc)}`}</title>
            </g>
          ))}

          <line x1={cursorX} x2={cursorX} y1={fluxTop - 8} y2={outcomeY + 12} className="replay-cursor-line" />
          <circle cx={cursorX} cy={fluxTop - 8} r="4" className="replay-cursor-cap" />
          <text x={left} y={height - 13} className="replay-chart-axis">{formatChartTime(domainStart)}</text>
          <text x={width - right} y={height - 13} textAnchor="end" className="replay-chart-axis">{formatChartTime(domainEnd)}</text>
        </svg>
      </div>
      <p className="replay-chart-note">Probability and baseline marks are issue-time values; no values are interpolated between forecast records.</p>
    </section>
  );
}

function renderBand(
  points: ReturnType<typeof validBandPoints>,
  color: string,
  label: string,
  x: (time: number) => number,
  y: (logFlux: number) => number,
) {
  return splitAtMissingIntervals(points).map((segment, segmentIndex) => {
    const path = segment.points.map((point, index) =>
      `${index === 0 ? "M" : "L"} ${x(point.time).toFixed(2)} ${y(point.logFlux).toFixed(2)}`,
    ).join(" ");
    return (
      <g key={`${label}-${segmentIndex}`}>
        {segment.points.length > 1 && <path d={path} fill="none" stroke={color} strokeWidth="2" />}
        {(points.length <= 180 || segment.points.length === 1 ? segment.points : []).map((point) => (
          <circle key={`${point.time}-${point.observation.product_id}-${point.observation.satellite_id}`} cx={x(point.time)} cy={y(point.logFlux)} r="3" fill={color}>
            <title>{`${label} ${point.observation.flux_w_m2} W/m² · sample ${formatUtc(point.observation.sample_at_utc)} · available ${formatUtc(point.observation.available_at_utc)} · ${point.observation.availability_basis}`}</title>
          </circle>
        ))}
      </g>
    );
  });
}

function formatChartTime(timestamp: number): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(timestamp) + " UTC";
}

function superscript(value: number): string {
  const digits: Record<string, string> = { "-": "⁻", "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹" };
  return String(value).split("").map((character) => digits[character]).join("");
}
