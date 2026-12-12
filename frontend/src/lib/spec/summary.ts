/** Plain-English summary of a spec, e.g. "Buy when RSI(14) crosses below 30 AND Close is above SMA(200)". */
import { OP_LABEL } from "@/lib/spec/model";
import { getIn, isObject } from "@/lib/spec/path";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const num = (v: unknown) =>
  typeof v === "number" ? v.toLocaleString("en-IN", { maximumFractionDigits: 6 }) : "?";
const ago = (offset: unknown) =>
  typeof offset === "number" && offset > 0 ? ` ${offset} bar${offset === 1 ? "" : "s"} ago` : "";

export function describeOperand(o: unknown): string {
  if (!isObject(o)) return "?";
  switch (o.type) {
    case "price":
      return `${cap(String(o.field ?? "?"))}${ago(o.offset)}`;
    case "constant":
      return num(o.value);
    case "indicator": {
      const params = isObject(o.params) ? Object.values(o.params).map(num).join(", ") : "";
      let text = `${String(o.ind ?? "?")}(${params})`;
      if (typeof o.output === "string") text += ` ${o.output.replace("_", " ")}`;
      if (typeof o.source === "string" && o.source !== "close") text += ` of ${cap(o.source)}`;
      return text + ago(o.offset);
    }
    default:
      return "?";
  }
}

const isGroup = (c: unknown) =>
  isObject(c) && (c.type === "all" || c.type === "any") && Array.isArray(c.conditions);

export function describeCondition(c: unknown, nested = false): string {
  if (!isObject(c)) return "?";
  if (c.type === "compare") {
    return `${describeOperand(c.left)} ${OP_LABEL[String(c.op)] ?? "?"} ${describeOperand(c.right)}`;
  }
  if (c.type === "not") return `NOT (${describeCondition(c.condition)})`;
  if (isGroup(c)) {
    const parts = (c.conditions as unknown[]).map((child) => describeCondition(child, true));
    const text = parts.join(c.type === "all" ? " AND " : " OR ");
    return nested && parts.length > 1 ? `(${text})` : text;
  }
  return "?";
}

function distance(d: unknown): string | null {
  if (!isObject(d)) return null;
  switch (d.type) {
    case "pct":
      return `${num(d.percent)}%`;
    case "points":
      return `₹${num(d.points)}`;
    case "atr":
      return `${num(d.multiple)} × ATR(${num(d.period)})`;
    case "risk_reward":
      return `${num(d.ratio)}R`;
    default:
      return "?";
  }
}

function sizing(s: unknown): string {
  if (!isObject(s)) return "?";
  switch (s.type) {
    case "percent_equity":
      return `${num(s.percent)}% of equity per trade`;
    case "fixed_capital":
      return `₹${num(s.amount)} per trade`;
    case "fixed_quantity":
      return `${num(s.quantity)} shares per trade`;
    case "risk_percent":
      return `risk ${num(s.percent)}% of equity per trade (to the stop)`;
    default:
      return "?";
  }
}

export type SummaryLine = { label: string; text: string };

export function summarize(spec: unknown): SummaryLine[] {
  const lines: SummaryLine[] = [];
  const at = (...p: string[]) => getIn(spec, p);

  const instruments = at("universe", "instruments");
  const symbols = Array.isArray(instruments)
    ? instruments.map((i) => (isObject(i) ? String(i.symbol ?? "?") : "?")).join(", ")
    : "?";
  const segment = String(at("universe", "segment") ?? "?").replace("equity_", "");
  lines.push({
    label: "Trade",
    text: `${symbols} on ${String(at("timeframe") ?? "?")} bars, ${segment}`,
  });

  const rules: [string[], string][] = [
    [["entry", "long"], "Buy when"],
    [["entry", "short"], "Short when"],
    [["exit", "long"], "Sell when"],
    [["exit", "short"], "Cover when"],
  ];
  for (const [path, verb] of rules) {
    const c = at(...path);
    if (c !== undefined)
      lines.push({ label: verb.split(" ")[0], text: `${verb} ${describeCondition(c)}` });
  }

  const exits = [
    ["Stop loss", distance(at("exit", "stop_loss"))],
    ["target", distance(at("exit", "target"))],
    ["trailing stop", distance(at("exit", "trailing_stop"))],
  ]
    .filter(([, v]) => v)
    .map(([k, v]) => `${k} ${v}`);
  const timeExit = at("exit", "time_exit");
  if (isObject(timeExit)) exits.push(`exit after ${num(timeExit.bars)} bars`);
  const squareOff = at("exit", "square_off_time");
  if (typeof squareOff === "string") exits.push(`square off at ${squareOff}`);
  if (exits.length) lines.push({ label: "Exits", text: cap(exits.join(" · ")) });

  lines.push({ label: "Size", text: cap(sizing(at("sizing"))) });

  const session = at("session");
  if (isObject(session)) {
    const parts: string[] = [];
    const w = session.trading_window;
    if (isObject(w)) parts.push(`signals ${String(w.start)}–${String(w.end)}`);
    if (typeof session.no_new_entries_after === "string") {
      parts.push(`no new entries after ${session.no_new_entries_after}`);
    }
    if (typeof session.max_trades_per_day === "number") {
      parts.push(
        `at most ${session.max_trades_per_day} trade${session.max_trades_per_day === 1 ? "" : "s"} a day`,
      );
    }
    if (parts.length) lines.push({ label: "Session", text: cap(parts.join(", ")) });
  }

  const bt = at("backtest");
  if (isObject(bt)) {
    const slip = isObject(bt.slippage)
      ? bt.slippage.type === "ticks"
        ? `${num(bt.slippage.ticks)} tick slippage`
        : `${num(bt.slippage.percent)}% slippage`
      : "? slippage";
    lines.push({
      label: "Test",
      text: `${String(bt.start_date)} to ${String(bt.end_date)} with ₹${num(bt.initial_capital)}, ${slip}, charges ${String(bt.charges_profile)}`,
    });
  }
  return lines;
}

export type SummaryChange = { label: string; before: string | null; after: string | null };

/** Summary lines that differ between two specs (added, removed or changed), by label. */
export function summaryChanges(before: unknown, after: unknown): SummaryChange[] {
  const a = new Map(summarize(before).map((l) => [l.label, l.text]));
  const b = new Map(summarize(after).map((l) => [l.label, l.text]));
  const out: SummaryChange[] = [];
  for (const [label, text] of b) {
    const old = a.get(label) ?? null;
    if (old !== text) out.push({ label, before: old, after: text });
  }
  for (const [label, text] of a) if (!b.has(label)) out.push({ label, before: text, after: null });
  return out;
}
