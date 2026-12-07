/**
 * Postgres JSONB stores object keys in its own order. Put a spec back into reading order:
 * known keys first (in the order the spec docs use), "type" first in every node, then the rest.
 */
const ORDER = [
  "spec_version",
  "metadata",
  "universe",
  "timeframe",
  "entry",
  "exit",
  "sizing",
  "session",
  "backtest",
  "type",
  "name",
  "description",
  "version",
  "created_by",
  "instruments",
  "segment",
  "exchange",
  "symbol",
  "long",
  "short",
  "stop_loss",
  "target",
  "trailing_stop",
  "time_exit",
  "square_off_time",
  "left",
  "op",
  "right",
  "conditions",
  "condition",
  "ind",
  "params",
  "source",
  "output",
  "field",
  "offset",
  "value",
  "trading_window",
  "start",
  "end",
  "no_new_entries_after",
  "max_trades_per_day",
  "start_date",
  "end_date",
  "initial_capital",
  "slippage",
  "charges_profile",
];
const RANK = new Map(ORDER.map((k, i) => [k, i]));

export function canonicalSpec(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canonicalSpec);
  if (!value || typeof value !== "object") return value;
  const entries = Object.entries(value as Record<string, unknown>).sort(
    ([a], [b]) => (RANK.get(a) ?? 999) - (RANK.get(b) ?? 999),
  );
  return Object.fromEntries(entries.map(([k, v]) => [k, canonicalSpec(v)]));
}
