import type { Time, UTCTimestamp } from "lightweight-charts";

/**
 * Lightweight Charts shows times as UTC. Daily bars use their IST date ("YYYY-MM-DD"), which
 * gives calendar axis labels; intraday bars are shifted to IST wall-clock time.
 */
export const IST = 19_800;

export function chartTime(epochSeconds: number, intraday: boolean): Time {
  const shifted = epochSeconds + IST;
  if (intraday) return shifted as UTCTimestamp;
  return new Date(shifted * 1000).toISOString().slice(0, 10);
}

export const isoToChartTime = (iso: string, intraday: boolean) =>
  chartTime(Math.round(Date.parse(iso) / 1000), intraday);
