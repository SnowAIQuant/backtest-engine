/**
 * The spec's vocabulary for the builder: labels, choices and new nodes. Shapes follow
 * backend/app/spec (the source of truth); the server validates everything.
 */
import type { Json, JsonObject } from "@/lib/spec/path";

export type Indicator = {
  name: string;
  description: string;
  params: Record<
    string,
    { type: "int" | "float"; default: number; min: number | null; max: number | null }
  >;
  outputs: string[];
  uses_source: boolean;
  intraday_only: boolean;
};

export const TIMEFRAMES = ["1m", "3m", "5m", "15m", "30m", "1h", "1d"] as const;
export const isIntraday = (tf: unknown) => typeof tf === "string" && tf !== "1d";

export const SEGMENTS = [
  ["equity_delivery", "Delivery (CNC)"],
  ["equity_intraday", "Intraday (MIS)"],
] as const;

export const PRICE_FIELDS = ["open", "high", "low", "close", "volume"] as const;

export const OPS = [
  ["gt", "is above"],
  ["gte", "is at or above"],
  ["lt", "is below"],
  ["lte", "is at or below"],
  ["eq", "equals"],
  ["crosses_above", "crosses above"],
  ["crosses_below", "crosses below"],
] as const;
export const OP_LABEL: Record<string, string> = Object.fromEntries(OPS);

export const GROUP_TYPES = ["all", "any"] as const;
export const MAX_UI_DEPTH = 3; // groups nest at most this deep in the builder

export const OPERAND_TYPES = [
  ["price", "Price"],
  ["indicator", "Indicator"],
  ["constant", "Number"],
] as const;

export const DISTANCE_TYPES = {
  pct: { label: "% of entry", field: "percent" },
  points: { label: "Points (₹)", field: "points" },
  atr: { label: "× ATR", field: "multiple" },
  risk_reward: { label: "× stop distance (R)", field: "ratio" },
} as const;
export type DistanceType = keyof typeof DISTANCE_TYPES;

export const SIZING_TYPES = {
  percent_equity: { label: "% of equity", field: "percent", unit: "%" },
  fixed_capital: { label: "Fixed capital", field: "amount", unit: "₹" },
  fixed_quantity: { label: "Fixed quantity", field: "quantity", unit: "shares" },
  risk_percent: { label: "Risk % of equity", field: "percent", unit: "%" },
} as const;
export type SizingType = keyof typeof SIZING_TYPES;

export const SLIPPAGE_TYPES = {
  pct: { label: "% of price", field: "percent" },
  ticks: { label: "Ticks", field: "ticks" },
} as const;

// ------------------------------------------------------------------ new nodes

export function newOperand(type: string, indicators: Indicator[] = []): JsonObject {
  if (type === "price") return { type: "price", field: "close" };
  if (type === "constant") return { type: "constant", value: 0 };
  const def = indicators.find((i) => i.name === "SMA") ?? indicators[0];
  return def
    ? newIndicator(def)
    : { type: "indicator", ind: "SMA", params: { period: 20 }, source: "close" };
}

/** An indicator operand with the registry's default params (written out explicitly). */
export function newIndicator(def: Indicator, previous?: JsonObject): JsonObject {
  const out: JsonObject = {
    type: "indicator",
    ind: def.name,
    params: Object.fromEntries(Object.entries(def.params).map(([k, p]) => [k, p.default])),
  };
  if (def.uses_source)
    out.source = typeof previous?.source === "string" ? previous.source : "close";
  if (def.outputs.length) out.output = def.outputs[0];
  if (typeof previous?.offset === "number" && previous.offset > 0) out.offset = previous.offset;
  return out;
}

export function newCompare(indicators: Indicator[] = []): JsonObject {
  return {
    type: "compare",
    left: newOperand("price"),
    op: "gt",
    right: newOperand("indicator", indicators),
  };
}

export const newGroup = (type: "all" | "any", child: Json): JsonObject => ({
  type,
  conditions: [child],
});

export function newDistance(type: DistanceType): JsonObject {
  if (type === "pct") return { type, percent: 1 };
  if (type === "points") return { type, points: 5 };
  if (type === "atr") return { type, multiple: 2, period: 14 };
  return { type, ratio: 2 };
}

export function newSizing(type: SizingType): JsonObject {
  if (type === "percent_equity") return { type, percent: 10 };
  if (type === "fixed_capital") return { type, amount: 100000 };
  if (type === "fixed_quantity") return { type, quantity: 1 };
  return { type, percent: 1 };
}

/** A starting spec for "Blank": the smallest valid strategy shape, ready to edit. */
export function blankSpec(): JsonObject {
  return {
    spec_version: "1.0",
    metadata: { name: "Untitled strategy", description: "", version: 1 },
    universe: {
      instruments: [{ type: "equity", exchange: "NSE", symbol: "RELIANCE" }],
      segment: "equity_delivery",
    },
    timeframe: "1d",
    entry: {
      long: {
        type: "compare",
        left: { type: "price", field: "close" },
        op: "crosses_above",
        right: { type: "indicator", ind: "SMA", params: { period: 50 }, source: "close" },
      },
    },
    exit: {
      long: {
        type: "compare",
        left: { type: "price", field: "close" },
        op: "crosses_below",
        right: { type: "indicator", ind: "SMA", params: { period: 50 }, source: "close" },
      },
    },
    sizing: { type: "percent_equity", percent: 50 },
    backtest: {
      start_date: "2020-01-01",
      end_date: "2024-12-31",
      initial_capital: 1000000,
      slippage: { type: "pct", percent: 0.05 },
      charges_profile: "zerodha_equity_delivery",
    },
  };
}
