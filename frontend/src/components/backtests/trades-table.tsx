"use client";

import { ArrowDown, ArrowUp, ArrowUpDown, Download } from "lucide-react";
import { useMemo, useState } from "react";

import { NativeSelect } from "@/components/native-select";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { Trade } from "@/lib/api/client";
import { downloadCsv, toCsv } from "@/lib/csv";
import { dateTime, money, num } from "@/lib/format";
import { cn } from "@/lib/utils";

type Key = keyof Trade;
type Column = {
  key: Key;
  label: string;
  numeric?: boolean;
  render?: (t: Trade) => React.ReactNode;
};

const signed = (v: number, text: string) => (
  <span
    className={cn(v > 0 && "text-[var(--viz-gain-text)]", v < 0 && "text-[var(--viz-loss-text)]")}
  >
    {text}
  </span>
);

const COLUMNS: Column[] = [
  { key: "id", label: "#", numeric: true },
  { key: "instrument", label: "Instrument" },
  { key: "side", label: "Side" },
  { key: "quantity", label: "Qty", numeric: true },
  { key: "entry_time", label: "Entry", render: (t) => dateTime(t.entry_time) },
  { key: "entry_price", label: "Entry ₹", numeric: true, render: (t) => num(t.entry_price) },
  { key: "exit_time", label: "Exit", render: (t) => dateTime(t.exit_time) },
  { key: "exit_price", label: "Exit ₹", numeric: true, render: (t) => num(t.exit_price) },
  {
    key: "net_pnl",
    label: "Net P&L",
    numeric: true,
    render: (t) => signed(t.net_pnl, money(t.net_pnl)),
  },
  {
    key: "return_pct",
    label: "Return",
    numeric: true,
    render: (t) =>
      signed(t.return_pct, `${t.return_pct > 0 ? "+" : ""}${t.return_pct.toFixed(2)}%`),
  },
  { key: "charges", label: "Charges", numeric: true, render: (t) => num(t.charges) },
  { key: "bars_held", label: "Bars", numeric: true },
  { key: "exit_reason", label: "Exit reason", render: (t) => t.exit_reason.replace("_", " ") },
];

const PAGE = 50;

export function TradesTable({ trades, filename }: { trades: Trade[]; filename: string }) {
  const [sort, setSort] = useState<{ key: Key; dir: 1 | -1 }>({ key: "id", dir: 1 });
  const [instrument, setInstrument] = useState("");
  const [side, setSide] = useState("");
  const [reason, setReason] = useState("");
  const [outcome, setOutcome] = useState("");
  const [query, setQuery] = useState("");
  const [shown, setShown] = useState(PAGE);

  const options = useMemo(
    () => ({
      instruments: [...new Set(trades.map((t) => t.instrument))].sort(),
      reasons: [...new Set(trades.map((t) => t.exit_reason))].sort(),
    }),
    [trades],
  );

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = trades.filter(
      (t) =>
        (!instrument || t.instrument === instrument) &&
        (!side || t.side === side) &&
        (!reason || t.exit_reason === reason) &&
        (!outcome || (outcome === "win" ? t.net_pnl > 0 : t.net_pnl < 0)) &&
        (!q || `${t.instrument} ${t.entry_time} ${t.exit_time}`.toLowerCase().includes(q)),
    );
    return filtered.sort((a, b) => {
      const x = a[sort.key];
      const y = b[sort.key];
      return (x < y ? -1 : x > y ? 1 : 0) * sort.dir;
    });
  }, [trades, instrument, side, reason, outcome, query, sort]);

  const total = rows.reduce((s, t) => s + t.net_pnl, 0);

  function toggle(key: Key) {
    setSort((s) => (s.key === key ? { key, dir: s.dir === 1 ? -1 : 1 } : { key, dir: 1 }));
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Input
          aria-label="Search trades"
          placeholder="Search instrument or date…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="h-8 w-48"
        />
        {options.instruments.length > 1 && (
          <NativeSelect
            aria-label="Instrument"
            value={instrument}
            onChange={(e) => setInstrument(e.target.value)}
          >
            <option value="">All instruments</option>
            {options.instruments.map((i) => (
              <option key={i}>{i}</option>
            ))}
          </NativeSelect>
        )}
        <NativeSelect aria-label="Side" value={side} onChange={(e) => setSide(e.target.value)}>
          <option value="">Long & short</option>
          <option value="long">Long</option>
          <option value="short">Short</option>
        </NativeSelect>
        <NativeSelect
          aria-label="Outcome"
          value={outcome}
          onChange={(e) => setOutcome(e.target.value)}
        >
          <option value="">Wins & losses</option>
          <option value="win">Wins</option>
          <option value="loss">Losses</option>
        </NativeSelect>
        <NativeSelect
          aria-label="Exit reason"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        >
          <option value="">All exit reasons</option>
          {options.reasons.map((r) => (
            <option key={r} value={r}>
              {r.replace("_", " ")}
            </option>
          ))}
        </NativeSelect>
        <span className="text-muted-foreground tabular ml-auto text-xs">
          {rows.length} of {trades.length} · net {money(total)}
        </span>
        <Button
          variant="outline"
          size="sm"
          disabled={rows.length === 0}
          onClick={() =>
            downloadCsv(
              filename,
              toCsv(
                rows as unknown as Record<string, unknown>[],
                COLUMNS.map((c) => c.key).concat(["gross_pnl"]) as string[],
              ),
            )
          }
        >
          <Download aria-hidden /> CSV
        </Button>
      </div>
      <div className="overflow-x-auto rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              {COLUMNS.map((c) => {
                const active = sort.key === c.key;
                const Icon = !active ? ArrowUpDown : sort.dir === 1 ? ArrowUp : ArrowDown;
                return (
                  <TableHead
                    key={c.key}
                    className={cn(c.numeric && "text-right")}
                    aria-sort={active ? (sort.dir === 1 ? "ascending" : "descending") : "none"}
                  >
                    <button
                      type="button"
                      onClick={() => toggle(c.key)}
                      className={cn(
                        "inline-flex items-center gap-1",
                        c.numeric && "flex-row-reverse",
                      )}
                    >
                      {c.label}
                      <Icon className={cn("size-3", !active && "opacity-40")} aria-hidden />
                    </button>
                  </TableHead>
                );
              })}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.slice(0, shown).map((t) => (
              <TableRow key={t.id}>
                {COLUMNS.map((c) => (
                  <TableCell
                    key={c.key}
                    className={cn("whitespace-nowrap", c.numeric && "tabular text-right")}
                  >
                    {c.render ? c.render(t) : String(t[c.key])}
                  </TableCell>
                ))}
              </TableRow>
            ))}
            {rows.length === 0 && (
              <TableRow>
                <TableCell
                  colSpan={COLUMNS.length}
                  className="text-muted-foreground py-8 text-center"
                >
                  No trades match the filters.
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </div>
      {rows.length > shown && (
        <Button
          variant="outline"
          size="sm"
          className="self-center"
          onClick={() => setShown((s) => s + PAGE)}
        >
          Show {Math.min(PAGE, rows.length - shown)} more
        </Button>
      )}
    </div>
  );
}
