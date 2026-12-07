"use client";

import {
  ColorType,
  createChart,
  CrosshairMode,
  TickMarkType,
  type Time,
  type DeepPartial,
  type ChartOptions,
  type IChartApi,
} from "lightweight-charts";
import { useCallback, useEffect, useState } from "react";

import type { VizColors } from "@/hooks/use-viz-colors";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Axis labels: "2021", "Mar", "3 Mar", "10:15" (times are already shifted to IST). */
function tickMarkFormatter(time: Time, type: TickMarkType): string {
  const d =
    typeof time === "string"
      ? new Date(`${time}T00:00:00Z`)
      : typeof time === "number"
        ? new Date(time * 1000)
        : new Date(Date.UTC(time.year, time.month - 1, time.day));
  switch (type) {
    case TickMarkType.Year:
      return String(d.getUTCFullYear());
    case TickMarkType.Month:
      return MONTHS[d.getUTCMonth()];
    case TickMarkType.DayOfMonth:
      return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
    default:
      return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
  }
}

export function baseOptions(c: VizColors): DeepPartial<ChartOptions> {
  return {
    autoSize: true,
    layout: {
      background: { type: ColorType.Solid, color: "transparent" },
      textColor: c["text-2"],
      fontFamily: "var(--font-geist-sans), system-ui, sans-serif",
      fontSize: 11,
      attributionLogo: false,
    },
    grid: {
      vertLines: { visible: false },
      horzLines: { color: c.grid }, // solid hairlines
    },
    rightPriceScale: { borderColor: c.axis },
    timeScale: { borderColor: c.axis, tickMarkFormatter },
    crosshair: { mode: CrosshairMode.Magnet },
  };
}

/**
 * Pass `container` as the chart element's ref. The chart is created when the element mounts
 * (React 19 callback ref with cleanup), takes the theme colors whenever they change, and is
 * removed with the element.
 */
/**
 * Charts removed with their element. On unmount React clears the callback ref (removing the
 * chart) before running effect cleanups, so cleanups must not touch a removed chart.
 */
const removed = new WeakSet<IChartApi>();

export function isRemoved(chart: IChartApi): boolean {
  return removed.has(chart);
}

export function useChart(colors: VizColors, extra?: DeepPartial<ChartOptions>) {
  const [chart, setChart] = useState<IChartApi | null>(null);

  const container = useCallback((element: HTMLDivElement | null) => {
    if (!element) return;
    const c = createChart(element, { autoSize: true });
    setChart(c);
    return () => {
      setChart(null);
      removed.add(c);
      c.remove();
    };
  }, []);

  useEffect(() => {
    if (!chart) return;
    const base = baseOptions(colors);
    chart.applyOptions({
      ...base,
      ...extra,
      timeScale: { ...base.timeScale, ...extra?.timeScale }, // keep the formatter and border
    });
  }, [chart, colors, extra]);

  return { container, chart };
}
