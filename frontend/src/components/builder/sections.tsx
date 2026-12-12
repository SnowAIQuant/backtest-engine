"use client";

import { Search, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { FieldProblems, NumberField, SelectField, TextField } from "@/components/builder/fields";
import { useAt, useBuilder, useFieldId } from "@/components/builder/context";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useDebounced } from "@/hooks/use-debounced";
import {
  DISTANCE_TYPES,
  type DistanceType,
  isIntraday,
  newDistance,
  newSizing,
  SEGMENTS,
  SIZING_TYPES,
  type SizingType,
  SLIPPAGE_TYPES,
  TIMEFRAMES,
} from "@/lib/spec/model";
import { insertIn, isObject, type Json, type Path } from "@/lib/spec/path";
import { stockHref } from "@/lib/stocks";
import { useChargesProfiles, useStocks } from "@/lib/queries";

// ------------------------------------------------------------------ instruments & timeframe

export function InstrumentsSection() {
  const { edit, update } = useBuilder();
  const [list] = useAt<Json[]>(["universe", "instruments"]);
  const instruments = Array.isArray(list) ? list : [];
  const [q, setQ] = useState("");
  const search = useStocks({ q: useDebounced(q.trim(), 250), segment: "EQ", limit: 8 });
  const has = (exchange: string, symbol: string) =>
    instruments.some((i) => isObject(i) && i.exchange === exchange && i.symbol === symbol);
  const add = (exchange: string, symbol: string) => {
    if (!symbol || has(exchange, symbol)) return;
    edit((s) =>
      insertIn(s, ["universe", "instruments"], instruments.length, {
        type: "equity",
        exchange,
        symbol,
      }),
    );
    setQ("");
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-2" data-path={JSON.stringify(["universe", "instruments"])}>
        <Label htmlFor="instrument-search">Instruments</Label>
        <ul className="flex flex-wrap gap-1.5" aria-label="Selected instruments">
          {instruments.map((inst, i) => {
            const label = isObject(inst) ? `${String(inst.exchange)}:${String(inst.symbol)}` : "?";
            return (
              <li
                key={i}
                className="flex flex-col gap-0.5"
                data-path={JSON.stringify(["universe", "instruments", i])}
              >
                <span className="bg-muted inline-flex items-center gap-1 rounded-md py-0.5 pr-0.5 pl-2 text-sm">
                  {isObject(inst) ? (
                    <Link
                      href={stockHref(String(inst.symbol))}
                      target="_blank"
                      title="Open its chart in a new tab"
                      className="hover:underline"
                    >
                      {label}
                    </Link>
                  ) : (
                    label
                  )}
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    aria-label={`Remove ${label}`}
                    onClick={() => update(["universe", "instruments", i], undefined)}
                  >
                    <X aria-hidden />
                  </Button>
                </span>
                <FieldProblems path={["universe", "instruments", i]} />
                <FieldProblems path={["universe", "instruments", i, "symbol"]} />
              </li>
            );
          })}
        </ul>
        <div className="relative max-w-sm">
          <Search aria-hidden className="text-muted-foreground absolute top-2 left-2.5 size-4" />
          <Input
            id="instrument-search"
            className="pl-8"
            placeholder="Search symbol or name, Enter adds NSE:SYMBOL"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                add("NSE", q.trim().toUpperCase());
              }
            }}
          />
        </div>
        {q.trim() && (
          <ul
            className="flex max-w-sm flex-col rounded-lg border text-sm"
            aria-label="Search results"
          >
            {(search.data?.items ?? []).map((r) => (
              <li key={r.key}>
                <button
                  type="button"
                  disabled={has(r.exchange, r.symbol)}
                  onClick={() => add(r.exchange, r.symbol)}
                  className="hover:bg-muted flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left disabled:opacity-50"
                >
                  <span>
                    <span className="font-medium">{r.symbol}</span>{" "}
                    <span className="text-muted-foreground">{r.name}</span>
                  </span>
                </button>
              </li>
            ))}
            {search.data?.total === 0 && (
              <li className="text-muted-foreground px-2.5 py-1.5">Nothing on Kite matches.</li>
            )}
          </ul>
        )}
        <FieldProblems path={["universe", "instruments"]} />
        <FieldProblems path={["universe"]} />
      </div>
      <div className="grid gap-3 @sm:grid-cols-2">
        <SelectField path={["universe", "segment"]} label="Segment" options={SEGMENTS} />
        <SelectField
          path={["timeframe"]}
          label="Timeframe"
          options={TIMEFRAMES.map((t) => [t, t === "1d" ? "1d (daily)" : t] as const)}
        />
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ stops & targets

function DistanceEditor({
  path,
  label,
  types,
  hint,
}: {
  path: Path;
  label: string;
  types: readonly DistanceType[];
  hint?: string;
}) {
  const { update } = useBuilder();
  const [value] = useAt(path);
  const typeId = useFieldId([...path, "type"]);
  const type = isObject(value) ? String(value.type) : "";
  const field = (DISTANCE_TYPES as Record<string, { field: string }>)[type]?.field;
  return (
    <div className="flex flex-col gap-1" data-path={JSON.stringify(path)}>
      <Label htmlFor={typeId}>{label}</Label>
      <div className="flex flex-wrap items-start gap-2">
        <select
          id={typeId}
          data-field={JSON.stringify([...path, "type"])}
          className="border-input dark:bg-input/30 h-8 rounded-lg border bg-transparent px-2.5 text-sm"
          value={value === undefined ? "" : type}
          onChange={(e) =>
            update(path, e.target.value ? newDistance(e.target.value as DistanceType) : undefined)
          }
        >
          <option value="">None</option>
          {types.map((t) => (
            <option key={t} value={t}>
              {DISTANCE_TYPES[t].label}
            </option>
          ))}
          {value !== undefined && !types.includes(type as DistanceType) && (
            <option value={type}>{type}</option>
          )}
        </select>
        {field && (
          <NumberField
            path={[...path, field]}
            label={`${label} ${field}`}
            inline
            step="any"
            className="w-28"
          />
        )}
        {type === "atr" && (
          <NumberField
            path={[...path, "period"]}
            label={`${label} ATR period`}
            inline
            step={1}
            unit="ATR period"
            className="w-40"
          />
        )}
      </div>
      {hint && <p className="text-muted-foreground text-xs">{hint}</p>}
      <FieldProblems path={[...path, "type"]} />
      <FieldProblems path={path} />
    </div>
  );
}

export function StopsSection() {
  const { update } = useBuilder();
  const [segment] = useAt(["universe", "segment"]);
  const [timeExit] = useAt(["exit", "time_exit"]);
  const [squareOff] = useAt(["exit", "square_off_time"]);
  const intraday = segment === "equity_intraday";
  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-4 @lg:grid-cols-2">
        <DistanceEditor
          path={["exit", "stop_loss"]}
          label="Stop loss"
          types={["pct", "points", "atr"]}
        />
        <DistanceEditor
          path={["exit", "target"]}
          label="Target"
          types={["pct", "points", "atr", "risk_reward"]}
          hint="R = a multiple of the stop distance (needs a stop loss)."
        />
        <DistanceEditor
          path={["exit", "trailing_stop"]}
          label="Trailing stop"
          types={["pct", "points", "atr"]}
          hint="Trails the best completed-bar price."
        />
        <div className="flex flex-col gap-1">
          <label className="flex items-center gap-2 text-sm font-medium">
            <input
              type="checkbox"
              checked={timeExit !== undefined}
              onChange={(e) =>
                update(
                  ["exit", "time_exit"],
                  e.target.checked ? { type: "bars", bars: 10 } : undefined,
                )
              }
            />
            Time exit
          </label>
          {timeExit !== undefined && (
            <NumberField
              path={["exit", "time_exit", "bars"]}
              label="Exit after"
              unit="bars in the trade"
              step={1}
              className="w-56"
            />
          )}
          <FieldProblems path={["exit", "time_exit"]} />
        </div>
      </div>
      {(intraday || squareOff !== undefined) && (
        <TextField
          path={["exit", "square_off_time"]}
          label="Square off at (IST)"
          type="time"
          optional
          className="w-48"
          hint={
            intraday
              ? "Required for intraday: open positions close at this time."
              : "Only allowed for intraday."
          }
        />
      )}
      <FieldProblems path={["exit"]} />
    </div>
  );
}

// ------------------------------------------------------------------ sizing

export function SizingSection() {
  const { update } = useBuilder();
  const [sizing] = useAt(["sizing"]);
  const type = isObject(sizing) ? String(sizing.type) : "";
  const def = (SIZING_TYPES as Record<string, { field: string; unit: string }>)[type];
  return (
    <div className="flex flex-wrap items-start gap-3">
      <SelectField
        path={["sizing", "type"]}
        label="Method"
        options={Object.entries(SIZING_TYPES).map(([k, v]) => [k, v.label] as const)}
        onSelect={(t) => update(["sizing"], newSizing(t as SizingType))}
        hint={
          type === "risk_percent"
            ? "Quantity = equity × % ÷ stop distance; needs a stop loss."
            : undefined
        }
      />
      {def && (
        <NumberField
          path={["sizing", def.field]}
          label="Amount"
          unit={def.unit}
          step="any"
          className="w-44"
        />
      )}
      <FieldProblems path={["sizing"]} className="basis-full" />
    </div>
  );
}

// ------------------------------------------------------------------ session

export function SessionSection() {
  const { update } = useBuilder();
  const [session] = useAt(["session"]);
  const [timeframe] = useAt(["timeframe"]);
  const on = session !== undefined;
  return (
    <div className="flex flex-col gap-3">
      <label className="flex items-center gap-2 text-sm font-medium">
        <input
          type="checkbox"
          checked={on}
          onChange={(e) =>
            update(
              ["session"],
              e.target.checked ? { trading_window: { start: "09:15", end: "15:30" } } : undefined,
            )
          }
        />
        Use session rules
      </label>
      {!isIntraday(timeframe) && !on && (
        <p className="text-muted-foreground text-xs">
          Session rules apply to intraday timeframes only.
        </p>
      )}
      {on && (
        <div className="grid gap-3 @sm:grid-cols-2 @2xl:grid-cols-4">
          <TextField
            path={["session", "trading_window", "start"]}
            label="Signals from (IST)"
            type="time"
          />
          <TextField
            path={["session", "trading_window", "end"]}
            label="Signals until (IST)"
            type="time"
          />
          <TextField
            path={["session", "no_new_entries_after"]}
            label="No new entries after"
            type="time"
            optional
          />
          <NumberField
            path={["session", "max_trades_per_day"]}
            label="Max trades a day"
            optional
            step={1}
            hint="Per instrument"
          />
          <FieldProblems
            path={["session", "trading_window"]}
            className="@sm:col-span-2 @2xl:col-span-4"
          />
        </div>
      )}
      <FieldProblems path={["session"]} />
    </div>
  );
}

// ------------------------------------------------------------------ backtest settings

export function BacktestSection() {
  const { update } = useBuilder();
  const [slippage] = useAt(["backtest", "slippage"]);
  const profiles = useChargesProfiles();
  const slipType = isObject(slippage) ? String(slippage.type) : "";
  return (
    <div className="grid gap-3 @sm:grid-cols-2 @2xl:grid-cols-3">
      <TextField path={["backtest", "start_date"]} label="Start date" type="date" />
      <TextField path={["backtest", "end_date"]} label="End date" type="date" />
      <NumberField
        path={["backtest", "initial_capital"]}
        label="Initial capital"
        unit="₹"
        step="any"
      />
      <div className="flex items-start gap-2">
        <SelectField
          path={["backtest", "slippage", "type"]}
          label="Slippage"
          options={Object.entries(SLIPPAGE_TYPES).map(([k, v]) => [k, v.label] as const)}
          onSelect={(t) =>
            update(
              ["backtest", "slippage"],
              t === "ticks" ? { type: "ticks", ticks: 1 } : { type: "pct", percent: 0.05 },
            )
          }
        />
        {slipType && (
          <NumberField
            path={["backtest", "slippage", slipType === "ticks" ? "ticks" : "percent"]}
            label="Slippage amount"
            unit={slipType === "ticks" ? "ticks" : "%"}
            step="any"
            className="w-32"
          />
        )}
      </div>
      <SelectField
        path={["backtest", "charges_profile"]}
        label="Charges"
        options={(profiles.data ?? []).map((p) => [p.name, p.description || p.name] as const)}
        className="@sm:col-span-2"
      />
      <FieldProblems path={["backtest", "slippage"]} className="@sm:col-span-full" />
      <FieldProblems path={["backtest"]} className="@sm:col-span-full" />
    </div>
  );
}
