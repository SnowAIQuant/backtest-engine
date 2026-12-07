/**
 * The example specs from docs/examples, copied byte-for-byte by `npm run sync:templates`
 * (the Docker build context is frontend/ only). A test fails if a copy is stale.
 */
import bollinger from "@/lib/spec/templates/bollinger_breakout.json";
import ema from "@/lib/spec/templates/ema_crossover.json";
import orb from "@/lib/spec/templates/opening_range_breakout.json";
import rsi from "@/lib/spec/templates/rsi_mean_reversion.json";
import supertrend from "@/lib/spec/templates/supertrend_intraday.json";
import type { JsonObject } from "@/lib/spec/path";

export type Template = { id: string; spec: JsonObject };

export const TEMPLATES: Template[] = [
  { id: "ema_crossover", spec: ema as unknown as JsonObject },
  { id: "rsi_mean_reversion", spec: rsi as unknown as JsonObject },
  { id: "bollinger_breakout", spec: bollinger as unknown as JsonObject },
  { id: "supertrend_intraday", spec: supertrend as unknown as JsonObject },
  { id: "opening_range_breakout", spec: orb as unknown as JsonObject },
];

/** A fresh copy, so edits never touch the imported module objects. */
export const cloneSpec = (spec: JsonObject): JsonObject => structuredClone(spec);
