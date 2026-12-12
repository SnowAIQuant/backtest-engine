import type { Schemas } from "@/lib/api/client";

/** Every instrument in the app is on NSE, so a stock's address is just its symbol. */
export const stockHref = (symbol: string) => `/stocks/${encodeURIComponent(symbol)}`;

export type Timeframe = Schemas["PricesOut"]["timeframe"];

/** Chart choices; `minutes` is null for daily bars. The server decides how far back each goes. */
export const CHARTS = [
  { timeframe: "1d", label: "Day", minutes: null },
  { timeframe: "1h", label: "1 hour", minutes: 60 },
  { timeframe: "30m", label: "30 min", minutes: 30 },
  { timeframe: "15m", label: "15 min", minutes: 15 },
  { timeframe: "5m", label: "5 min", minutes: 5 },
  { timeframe: "1m", label: "1 min", minutes: 1 },
] as const;

export type Chart = (typeof CHARTS)[number];
