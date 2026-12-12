import type { Quote } from "@/lib/api/client";
import { IST } from "@/lib/chart-time";

export type Bar = { ts: number; open: number; high: number; low: number; close: number };

const DAY = 86_400;
const OPEN = 9.25 * 3600; // 09:15 IST
const SESSION = 6.25 * 3600; // to 15:30

/**
 * The last bar with the latest price in it, or the bar that price has just started. Null when
 * the price adds nothing: market closed, or older than the last bar. `ts` is in epoch seconds.
 */
export function liveBar(last: Bar, quote: Quote, minutes: number | null): Bar | null {
  if (!quote.market_open || !quote.time) return null;
  const at = Math.floor(Date.parse(quote.time) / 1000) + IST;
  const open = Math.floor(at / DAY) * DAY + OPEN;
  const into = at - open;
  if (into < 0 || into >= SESSION) return null;
  const step = minutes === null ? DAY : minutes * 60;
  const ts = open + Math.floor(into / step) * step - IST;
  if (ts < last.ts) return null;
  const p = quote.price;
  if (minutes === null)
    return {
      ts,
      open: quote.open ?? p,
      high: Math.max(quote.high ?? p, p),
      low: Math.min(quote.low ?? p, p),
      close: p,
    };
  if (ts > last.ts) return { ts, open: p, high: p, low: p, close: p };
  return { ...last, high: Math.max(last.high, p), low: Math.min(last.low, p), close: p };
}
