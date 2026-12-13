import { useEffect, useMemo, useRef } from "react";
import { init, use } from "echarts/core";
import { LineChart, type LineSeriesOption } from "echarts/charts";
import { GridComponent, TooltipComponent, DataZoomComponent, LegendComponent, MarkLineComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import type { Observation } from "../../api/types/contracts";
import { isUsableFlux, validBandPoints, splitAtMissingIntervals, sourceSwitches } from "./chart";

use([LineChart, GridComponent, TooltipComponent, DataZoomComponent, LegendComponent, MarkLineComponent, SVGRenderer]);

const bands = [
  { key: "xrs_a", name: "XRS-A · 0.5–4 Å", color: "#80bcff" },
  { key: "xrs_b", name: "XRS-B · 1–8 Å", color: "#ffc366" },
] as const;
const utc = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });

export default function InteractiveFlux({ observations, loading }: { observations: Observation[]; loading: boolean }) {
  const container = useRef<HTMLDivElement>(null);
  const data = useMemo(() => bands.map(band => ({ ...band, points: validBandPoints(observations, band.key) })), [observations]);
  const hasData = data.some(band => band.points.length);
  useEffect(() => {
    if (!container.current || !hasData || !container.current.clientWidth) return;
    const chart = init(container.current, undefined, { renderer: "svg" });
    const switches = sourceSwitches(observations);
    const series: LineSeriesOption[] = data.map((band, index) => {
      const samples: Array<[number, number | null]> = [];
      for (const segment of splitAtMissingIntervals(band.points)) {
        if (samples.length) samples.push([(samples[samples.length - 1][0] + segment.points[0].time) / 2, null]);
        for (const point of segment.points) samples.push([point.time, point.observation.flux_w_m2]);
      }
      return { name: band.name, type: "line", data: samples, symbol: "circle", symbolSize: (_, params) => {
          const i = params.dataIndex;
          // Isolated valid samples must remain visible between two gaps.
          return samples.length < 75 || (samples[i - 1]?.[1] == null && samples[i + 1]?.[1] == null) ? 4 : 0;
        },
        showSymbol: true, showAllSymbol: true, lineStyle: { width: 2, color: band.color }, itemStyle: { color: band.color }, connectNulls: false,
        markLine: { precision: 10, silent: true, symbol: "none", lineStyle: { color: "#748aa5", width: 1 },
          label: { position: "insideEndTop", color: "#c8d7e8", fontSize: 12, formatter: "{b}" },
          data: index === 0 ? switches.map(time => ({ xAxis: time, name: "Source switch" })) :
            [{ yAxis: 1e-5, name: "M1.0", lineStyle: { color: "#d7a85d" } }] } };
    });
    chart.setOption({
      useUTC: true, animation: false, textStyle: { color: "#dbeafa", fontFamily: "Inter Variable, sans-serif" },
      grid: { top: 40, bottom: 52, left: 56, right: 24 },
      legend: { top: 0, textStyle: { color: "#dce7f6", fontSize: 13 } },
      tooltip: { trigger: "axis", renderMode: "richText", confine: true,
        backgroundColor: "#091321", borderColor: "#566779", textStyle: { color: "#f2f6fb" },
        axisPointer: { type: "cross", snap: true, label: { formatter: ({ value, axisDimension }: { value: number; axisDimension: string }) => axisDimension === "x" ? utc.format(value) + " UTC" : Number(value).toExponential(2) } },
        valueFormatter: (value: number) => value == null ? "Missing" : Number(value).toExponential(2) + " W/m²" },
      xAxis: { type: "time", splitNumber: 3, axisLabel: { hideOverlap: true, color: "#aebfd4", formatter: (t: number) => utc.format(t) } },
      yAxis: { type: "log", min: ({ min }: { min: number }) => Math.min(1e-9, 10 ** Math.floor(Math.log10(min))),
        max: ({ max }: { max: number }) => Math.max(1e-3, 10 ** Math.ceil(Math.log10(max))),
        axisLabel: { color: "#aebfd4", formatter: (v: number) => "10" + String(Math.round(Math.log10(v))).split("").map(c => c === "-" ? "⁻" : "⁰¹²³⁴⁵⁶⁷⁸⁹"[Number(c)]).join("") },
        splitLine: { lineStyle: { color: "#273343", type: "dashed" } } },
      dataZoom: [{ type: "slider", height: 14, bottom: 4, showDetail: false, brushSelect: false, borderColor: "#314254", fillerColor: "#80bcff24" }],
      series
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(container.current);
    return () => { observer.disconnect(); chart.dispose(); };
  }, [data, hasData, observations]);
  return <div>
    {hasData ? <div ref={container} className="flux-plot" role="img" aria-label="GOES X-ray flux versus UTC time on a logarithmic scale" /> :
      <p className="live-chart-empty">{loading ? "Loading observation samples…" : "No usable GOES flux in this window."}</p>}
    <div className="flux-summary">{data.map(band => <span key={band.key}>{band.name}: {band.points.length ? band.points.length + " valid samples" : "no valid samples"}</span>)}</div>
    {observations.some(row => !isUsableFlux(row)) && <p className="window-note">Quality-flagged, missing and non-positive measurements are excluded.</p>}
    {hasData && <details className="sample-values"><summary>Inspect sample values (UTC)</summary>
      <div>{data.map(band => <p key={band.key}>{band.name} · Latest usable reading {band.points.length ? band.points.at(-1)!.observation.flux_w_m2?.toExponential(2) + " W/m² at " + utc.format(band.points.at(-1)!.time) + " UTC" : "unavailable"}</p>)}</div></details>}
  </div>;
}
