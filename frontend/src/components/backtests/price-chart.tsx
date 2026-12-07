"use client";

import {
  CandlestickSeries,
  createSeriesMarkers,
  type MouseEventParams,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useMemo, useState } from "react";

import { NativeSelect } from "@/components/native-select";
import { ErrorNote } from "@/components/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { isRemoved, useChart } from "@/hooks/use-chart";
import { useVizColors } from "@/hooks/use-viz-colors";
import type { Trade } from "@/lib/api/client";
import { money, num } from "@/lib/format";
import { usePrices } from "@/lib/queries";

/**
 * Lightweight Charts shows times as UTC. Daily bars use their IST date ("YYYY-MM-DD"), which
 * gives calendar axis labels; intraday bars are shifted to IST wall-clock time.
 */
const IST = 19_800;

function chartTime(epochSeconds: number, intraday: boolean): Time {
  const shifted = epochSeconds + IST;
  if (intraday) return shifted as UTCTimestamp;
  return new Date(shifted * 1000).toISOString().slice(0, 10);
}

const isoToChartTime = (iso: string, intraday: boolean) =>
  chartTime(Math.round(Date.parse(iso) / 1000), intraday);

type Hit = { kind: "entry" | "exit"; trade: Trade };

type Ohlc = { open: number; high: number; low: number; close: number };

export function PriceChart({
  runId,
  instruments,
  trades,
  intraday,
}: {
  runId: number;
  instruments: string[];
  trades: Trade[];
  intraday: boolean;
}) {
  const [instrument, setInstrument] = useState(instruments[0] ?? null);
  const prices = usePrices(runId, instrument);
  const colors = useVizColors();
  const extra = useMemo(
    () => ({ timeScale: { timeVisible: intraday, secondsVisible: false } }),
    [intraday],
  );
  const { container, chart } = useChart(colors, extra);
  const [hover, setHover] = useState<Ohlc | null>(null);

  const mine = useMemo(
    () => trades.filter((t) => t.instrument === instrument),
    [trades, instrument],
  );
  const [hits, setHits] = useState<Hit[]>([]);
  // trades by chart time, for the hover readout
  const byTime = useMemo(() => {
    const map = new Map<string, Hit[]>();
    const add = (time: Time, hit: Hit) => {
      const key = String(time);
      map.set(key, [...(map.get(key) ?? []), hit]);
    };
    for (const t of mine) {
      add(isoToChartTime(t.entry_time, intraday), { kind: "entry", trade: t });
      add(isoToChartTime(t.exit_time, intraday), { kind: "exit", trade: t });
    }
    return map;
  }, [mine, intraday]);

  useEffect(() => {
    const data = prices.data;
    if (!chart || !data) return;
    const series = chart.addSeries(CandlestickSeries, {
      upColor: colors.up,
      downColor: colors.down,
      wickUpColor: colors.up,
      wickDownColor: colors.down,
      borderVisible: false,
    });
    series.setData(
      data.ts.map((t, i) => ({
        time: chartTime(t, intraday),
        open: data.open[i],
        high: data.high[i],
        low: data.low[i],
        close: data.close[i],
      })),
    );
    // Shape carries the meaning (arrow = entry, circle = exit); details appear on hover rather
    // than as a label on every marker.
    const markers: SeriesMarker<Time>[] = mine.flatMap((t) => {
      const long = t.side === "long";
      return [
        {
          time: isoToChartTime(t.entry_time, intraday),
          position: long ? "belowBar" : "aboveBar",
          shape: long ? "arrowUp" : "arrowDown",
          color: long ? colors.up : colors.down,
        },
        {
          time: isoToChartTime(t.exit_time, intraday),
          position: long ? "aboveBar" : "belowBar",
          shape: "circle",
          color: colors["text-2"],
        },
      ] satisfies SeriesMarker<Time>[];
    });
    const order = (t: Time) => (typeof t === "string" ? Date.parse(t) / 1000 : (t as number));
    markers.sort((a, b) => order(a.time) - order(b.time));
    const plugin = createSeriesMarkers(series, markers);
    chart.timeScale().fitContent();
    // Snap the readout to the nearest trade bar within ~6 px: with thousands of bars, a
    // marker is often narrower than a pixel.
    const times = data.ts.map((t) => String(chartTime(t, intraday)));
    const hitBars = times.flatMap((t, i) => (byTime.has(t) ? [i] : []));
    const nearestHits = (logical: number | undefined, width: number): Hit[] => {
      if (logical === undefined || hitBars.length === 0) return [];
      const range = chart.timeScale().getVisibleLogicalRange();
      const barsPerPx = range ? (range.to - range.from) / Math.max(width, 1) : 1;
      const tolerance = Math.max(0.5, 6 * barsPerPx);
      let best = -1;
      for (const i of hitBars) {
        if (
          Math.abs(i - logical) <= tolerance &&
          (best < 0 || Math.abs(i - logical) < Math.abs(best - logical))
        ) {
          best = i;
        }
      }
      return best < 0 ? [] : (byTime.get(times[best]) ?? []);
    };
    const onMove = (p: MouseEventParams) => {
      const bar = p.seriesData.get(series) as Ohlc | undefined;
      setHover(bar ?? null);
      setHits(nearestHits(p.logical, chart.timeScale().width()));
    };
    chart.subscribeCrosshairMove(onMove);
    return () => {
      if (isRemoved(chart)) return;
      chart.unsubscribeCrosshairMove(onMove);
      plugin.detach();
      chart.removeSeries(series);
    };
  }, [chart, prices.data, mine, colors, intraday, byTime]);

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3 text-xs">
        {instruments.length > 1 && (
          <NativeSelect
            aria-label="Instrument"
            value={instrument ?? ""}
            onChange={(e) => setInstrument(e.target.value)}
          >
            {instruments.map((i) => (
              <option key={i} value={i}>
                {i}
              </option>
            ))}
          </NativeSelect>
        )}
        <span className="text-muted-foreground">
          {mine.length} trade{mine.length === 1 ? "" : "s"} · ▲ entry · ● exit · hover a marker for
          details
        </span>
        {hover && (
          <span className="tabular text-muted-foreground ml-auto">
            O {num(hover.open)} H {num(hover.high)} L {num(hover.low)} C {num(hover.close)}
          </span>
        )}
      </div>
      <div className="min-h-5 text-xs" aria-live="polite">
        {hits.map(({ kind, trade: t }) => (
          <span key={`${kind}${t.id}`} className="tabular mr-4">
            #{t.id}{" "}
            {kind === "entry"
              ? `${t.side === "long" ? "Buy" : "Short"} ${t.quantity} @ ${num(t.entry_price)}`
              : `Exit @ ${num(t.exit_price)} (${t.exit_reason.replace("_", " ")}), ${money(t.net_pnl)} / ${t.return_pct > 0 ? "+" : ""}${t.return_pct.toFixed(2)}%`}
          </span>
        ))}
      </div>
      {prices.error && <ErrorNote error={prices.error} />}
      <div className="relative h-96 w-full">
        {prices.isPending && <Skeleton className="absolute inset-0" />}
        <div
          ref={container}
          className="h-full w-full"
          role="img"
          aria-label={`Price of ${instrument} with trade entries and exits`}
        />
      </div>
    </div>
  );
}
