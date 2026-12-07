"use client";

import {
  AreaSeries,
  LineSeries,
  LineType,
  type IChartApi,
  type ISeriesApi,
  type LogicalRange,
  type MouseEventParams,
  type Time,
} from "lightweight-charts";
import { useEffect, useMemo, useState } from "react";

import { isRemoved, useChart } from "@/hooks/use-chart";
import { useVizColors } from "@/hooks/use-viz-colors";
import type { Results } from "@/lib/api/client";
import { date, money, pct } from "@/lib/format";

type Daily = Results["equity"]["daily"];

function compactInr(v: number): string {
  if (Math.abs(v) >= 1e7) return `₹${(v / 1e7).toFixed(2)}Cr`;
  if (Math.abs(v) >= 1e5) return `₹${(v / 1e5).toFixed(2)}L`;
  return `₹${Math.round(v).toLocaleString("en-IN")}`;
}

function Swatch({ color, label }: { color: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <span
        className="inline-block h-0.5 w-4 rounded-full"
        style={{ background: color }}
        aria-hidden
      />
      {label}
    </span>
  );
}

/** Shows the whole period on both charts, then keeps their visible ranges in step. Call it
 * after the effects that add the series, so the first fit sees the data. */
function useSyncedRange(a: IChartApi | null, b: IChartApi | null, data: unknown) {
  useEffect(() => {
    if (!a || !b) return;
    a.timeScale().fitContent();
    b.timeScale().fitContent();
    let busy = false;
    const link = (from: IChartApi, to: IChartApi) => (range: LogicalRange | null) => {
      if (busy || !range) return;
      busy = true;
      to.timeScale().setVisibleLogicalRange(range);
      busy = false;
    };
    const ab = link(a, b);
    const ba = link(b, a);
    a.timeScale().subscribeVisibleLogicalRangeChange(ab);
    b.timeScale().subscribeVisibleLogicalRangeChange(ba);
    return () => {
      if (!isRemoved(a)) a.timeScale().unsubscribeVisibleLogicalRangeChange(ab);
      if (!isRemoved(b)) b.timeScale().unsubscribeVisibleLogicalRangeChange(ba);
    };
  }, [a, b, data]);
}

export function EquityCharts({
  daily,
  benchmarkName,
}: {
  daily: Daily;
  benchmarkName: string | null;
}) {
  const colors = useVizColors();
  const { container: equityContainer, chart: equityChart } = useChart(colors);
  const { container: drawdownContainer, chart: drawdownChart } = useChart(colors);
  const [hover, setHover] = useState<number | null>(null);

  const hasBench = daily.benchmark !== null && daily.benchmark !== undefined;
  const index = useMemo(() => new Map(daily.date.map((d, i) => [d, i])), [daily.date]);

  // Equity (+ benchmark) on one ₹ axis: both start from the same capital.
  useEffect(() => {
    const chart = equityChart;
    if (!chart) return;
    const series: ISeriesApi<"Line">[] = [];
    const strategy = chart.addSeries(LineSeries, {
      color: colors["series-1"],
      lineWidth: 2,
      title: "Strategy", // direct label on the price scale
      priceFormat: { type: "custom", formatter: compactInr },
    });
    strategy.setData(daily.date.map((d, i) => ({ time: d as Time, value: daily.equity[i] })));
    series.push(strategy);
    if (hasBench) {
      const bench = chart.addSeries(LineSeries, {
        color: colors["series-2"],
        lineWidth: 2,
        title: benchmarkName ?? "Benchmark",
        priceFormat: { type: "custom", formatter: compactInr },
      });
      bench.setData(
        daily.date.flatMap((d, i) => {
          const v = daily.benchmark?.[i];
          return v === null || v === undefined ? [] : [{ time: d as Time, value: v }];
        }),
      );
      series.push(bench);
    }
    const onMove = (p: MouseEventParams) => {
      setHover(p.time !== undefined ? (index.get(String(p.time)) ?? null) : null);
    };
    chart.subscribeCrosshairMove(onMove);
    return () => {
      if (isRemoved(chart)) return;
      chart.unsubscribeCrosshairMove(onMove);
      series.forEach((s) => chart.removeSeries(s));
    };
  }, [equityChart, daily, hasBench, benchmarkName, colors, index]);

  // Drawdown as a negative area from 0.
  useEffect(() => {
    const chart = drawdownChart;
    if (!chart) return;
    const area = chart.addSeries(AreaSeries, {
      lineColor: colors.down,
      topColor: `${colors.down}55`,
      bottomColor: `${colors.down}10`,
      lineWidth: 2,
      lineType: LineType.WithSteps,
      invertFilledArea: true,
      title: "Drawdown",
      priceFormat: { type: "custom", formatter: (v: number) => `${v.toFixed(1)}%` },
    });
    area.setData(daily.date.map((d, i) => ({ time: d as Time, value: daily.drawdown[i] * 100 })));
    const onMove = (p: MouseEventParams) => {
      setHover(p.time !== undefined ? (index.get(String(p.time)) ?? null) : null);
    };
    chart.subscribeCrosshairMove(onMove);
    return () => {
      if (isRemoved(chart)) return;
      chart.unsubscribeCrosshairMove(onMove);
      chart.removeSeries(area);
    };
  }, [drawdownChart, daily, colors, index]);

  // re-fit when the data or the theme (which rebuilds the series) changes
  const fitKey = useMemo(() => ({ daily, colors }), [daily, colors]);
  useSyncedRange(equityChart, drawdownChart, fitKey);

  const i = hover ?? daily.date.length - 1;
  const bench = daily.benchmark?.[i];

  return (
    <div className="flex flex-col gap-2">
      {/* legend doubles as the hover readout */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs" aria-live="polite">
        <span className="text-muted-foreground tabular">{date(daily.date[i])}</span>
        <Swatch color={colors["series-1"]} label={`Strategy ${money(daily.equity[i])}`} />
        {hasBench && (
          <Swatch
            color={colors["series-2"]}
            label={`${benchmarkName ?? "Benchmark"} ${bench === null || bench === undefined ? "—" : money(bench)}`}
          />
        )}
        <Swatch color={colors.down} label={`Drawdown ${pct(daily.drawdown[i], 1)}`} />
      </div>
      <div
        ref={equityContainer}
        className="h-72 w-full"
        role="img"
        aria-label="Equity curve compared with the benchmark"
      />
      <div className="text-muted-foreground text-xs font-medium">Drawdown</div>
      <div
        ref={drawdownContainer}
        className="h-36 w-full"
        role="img"
        aria-label="Drawdown from the running peak"
      />
    </div>
  );
}
