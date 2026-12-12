"use client";

import { LineSeries, type Time } from "lightweight-charts";
import { useEffect } from "react";

import { isRemoved, useChart } from "@/hooks/use-chart";
import { useVizColors } from "@/hooks/use-viz-colors";

function compactInr(v: number): string {
  if (Math.abs(v) >= 1e7) return `₹${(v / 1e7).toFixed(2)}Cr`;
  if (Math.abs(v) >= 1e5) return `₹${(v / 1e5).toFixed(2)}L`;
  return `₹${Math.round(v).toLocaleString("en-IN")}`;
}

/** One equity line ([date, value] pairs). */
export function CurveChart({ points, label }: { points: [string, number][]; label: string }) {
  const colors = useVizColors();
  const { container, chart } = useChart(colors);
  useEffect(() => {
    if (!chart) return;
    const s = chart.addSeries(LineSeries, {
      color: colors["series-1"],
      lineWidth: 2,
      title: label,
      priceFormat: { type: "custom", formatter: compactInr },
    });
    s.setData(points.map(([d, v]) => ({ time: d as Time, value: v })));
    chart.timeScale().fitContent();
    return () => {
      if (!isRemoved(chart)) chart.removeSeries(s);
    };
  }, [chart, points, label, colors]);
  return <div ref={container} className="h-64 w-full" role="img" aria-label={`${label} equity`} />;
}
