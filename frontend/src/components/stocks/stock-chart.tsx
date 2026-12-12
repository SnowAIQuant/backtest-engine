"use client";

import {
  CandlestickSeries,
  HistogramSeries,
  type ISeriesApi,
  type MouseEventParams,
} from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";

import { ErrorNote } from "@/components/page-header";
import { isRemoved, useChart } from "@/hooks/use-chart";
import { useVizColors } from "@/hooks/use-viz-colors";
import type { Quote } from "@/lib/api/client";
import { chartTime } from "@/lib/chart-time";
import { num } from "@/lib/format";
import { type Bar, liveBar } from "@/lib/live-bar";
import { useStockPrices } from "@/lib/queries";
import type { Chart } from "@/lib/stocks";

const volumeText = new Intl.NumberFormat("en-IN");

/** Candles with volume below; the newest candle follows the live price. */
export function StockChart({
  instrument,
  chart: choice,
  quote,
}: {
  instrument: string;
  chart: Chart;
  quote: Quote | undefined;
}) {
  const intraday = choice.minutes !== null;
  const prices = useStockPrices(instrument, choice.timeframe, !!quote?.market_open && intraday);
  const colors = useVizColors();
  const extra = useMemo(
    () => ({ timeScale: { timeVisible: intraday, secondsVisible: false } }),
    [intraday],
  );
  const { container, chart } = useChart(colors, extra);
  const series = useRef<{
    candles: ISeriesApi<"Candlestick">;
    volume: ISeriesApi<"Histogram">;
  } | null>(null);
  const [hover, setHover] = useState<(Bar & { volume: number }) | null>(null);
  const fitted = useRef(false); // refreshes keep the user's zoom
  const newest = useRef<Bar | null>(null);
  const data = prices.data;

  useEffect(() => {
    if (!chart) return;
    const c = chart.addSeries(CandlestickSeries, {
      upColor: colors.up,
      downColor: colors.down,
      wickUpColor: colors.up,
      wickDownColor: colors.down,
      borderVisible: false,
    });
    const v = chart.addSeries(
      HistogramSeries,
      { color: colors.axis, priceFormat: { type: "volume" }, priceLineVisible: false },
      1,
    );
    chart.panes()[1]?.setStretchFactor(0.25);
    fitted.current = false;
    series.current = { candles: c, volume: v };
    return () => {
      series.current = null;
      if (isRemoved(chart)) return;
      chart.removeSeries(c);
      chart.removeSeries(v);
    };
  }, [chart, colors]);

  useEffect(() => {
    if (!chart || !series.current || !data) return;
    const { candles, volume } = series.current;
    const n = data.ts.length;
    candles.setData(
      data.ts.map((t, i) => ({
        time: chartTime(t, intraday),
        open: data.open[i],
        high: data.high[i],
        low: data.low[i],
        close: data.close[i],
      })),
    );
    volume.setData(
      data.ts.map((t, i) => ({ time: chartTime(t, intraday), value: data.volume[i] })),
    );
    newest.current = {
      ts: data.ts[n - 1],
      open: data.open[n - 1],
      high: data.high[n - 1],
      low: data.low[n - 1],
      close: data.close[n - 1],
    };
    if (!fitted.current) {
      // the latest stretch at a readable width; scroll or zoom out for the rest
      chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - 250), to: n + 5 });
      fitted.current = true;
    }
    const at = new Map(data.ts.map((t, i) => [String(chartTime(t, intraday)), i]));
    const onMove = (p: MouseEventParams) => {
      const i = p.time === undefined ? undefined : at.get(String(p.time));
      setHover(
        i === undefined
          ? null
          : {
              ts: data.ts[i],
              open: data.open[i],
              high: data.high[i],
              low: data.low[i],
              close: data.close[i],
              volume: data.volume[i],
            },
      );
    };
    chart.subscribeCrosshairMove(onMove);
    return () => {
      if (!isRemoved(chart)) chart.unsubscribeCrosshairMove(onMove);
    };
  }, [chart, colors, data, intraday]);

  useEffect(() => {
    if (!chart || !series.current || !quote || !data || !newest.current) return;
    const bar = liveBar(newest.current, quote, choice.minutes);
    if (!bar) return;
    newest.current = bar;
    const { ts, ...ohlc } = bar;
    series.current.candles.update({ time: chartTime(ts, intraday), ...ohlc });
  }, [chart, colors, quote, data, choice.minutes, intraday]);

  const when = hover && new Date(hover.ts * 1000);
  return (
    <div className="flex flex-col gap-2">
      <p className="tabular text-muted-foreground min-h-5 text-xs">
        {hover && when
          ? `${when.toLocaleString("en-IN", {
              timeZone: "Asia/Kolkata",
              dateStyle: "medium",
              ...(intraday && { timeStyle: "short" }),
            })} · O ${num(hover.open)} H ${num(hover.high)} L ${num(hover.low)} C ${num(hover.close)} · Volume ${volumeText.format(hover.volume)}`
          : "Hover for prices. Drag to move, scroll to zoom."}
      </p>
      {prices.error && <ErrorNote error={prices.error} />}
      <div className="relative h-[28rem] w-full">
        {prices.isPending && (
          <div
            role="status"
            className="text-muted-foreground bg-muted/50 absolute inset-0 z-10 flex animate-pulse items-center justify-center rounded-lg text-sm"
          >
            Getting prices from Kite…
          </div>
        )}
        <div
          ref={container}
          className="h-full w-full"
          role="img"
          aria-label={`${choice.label} price chart of ${instrument}`}
        />
      </div>
    </div>
  );
}
