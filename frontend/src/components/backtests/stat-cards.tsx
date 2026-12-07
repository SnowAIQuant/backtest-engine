import { Card, CardContent } from "@/components/ui/card";
import type { Results } from "@/lib/api/client";
import { duration, money, num, pct, tone } from "@/lib/format";
import { cn } from "@/lib/utils";

type Metrics = Results["metrics"];

function Stat({
  label,
  value,
  sub,
  signed,
}: {
  label: string;
  value: string;
  sub?: string;
  signed?: number | null;
}) {
  const t = signed === undefined ? "neutral" : tone(signed);
  return (
    <Card size="sm">
      <CardContent className="flex flex-col gap-1">
        <span className="text-muted-foreground text-xs">{label}</span>
        <span
          className={cn(
            "text-2xl font-semibold tracking-tight",
            t === "gain" && "text-[var(--viz-gain-text)]",
            t === "loss" && "text-[var(--viz-loss-text)]",
          )}
        >
          {t === "gain" && <span aria-hidden>▲ </span>}
          {t === "loss" && <span aria-hidden>▼ </span>}
          {value}
        </span>
        {sub && <span className="text-muted-foreground text-xs">{sub}</span>}
      </CardContent>
    </Card>
  );
}

export function StatCards({ m }: { m: Metrics }) {
  const b = m.benchmark;
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      <Stat
        label="Total return"
        value={pct(m.total_return, 2, true)}
        signed={m.total_return}
        sub={
          b
            ? `${b.name.replace("NSE:", "")} ${pct(b.total_return, 1, true)}`
            : money(m.final_equity)
        }
      />
      <Stat
        label="CAGR"
        value={pct(m.cagr, 2, true)}
        signed={m.cagr}
        sub={b ? `benchmark ${pct(b.cagr, 1, true)}` : undefined}
      />
      <Stat
        label="Sharpe"
        value={num(m.sharpe)}
        sub={`Sortino ${num(m.sortino)} · rf ${pct(m.risk_free_rate, 1)}`}
      />
      <Stat
        label="Max drawdown"
        value={pct(m.drawdown.max_drawdown_pct, 1)}
        sub={`${money(m.drawdown.max_drawdown_value)} · ${m.drawdown.longest_duration_days} days longest`}
      />
      <Stat
        label="Win rate"
        value={pct(m.trades.win_rate, 1)}
        sub={`profit factor ${m.trades.profit_factor === null ? (m.trades.count && !m.trades.losses ? "∞" : "—") : num(m.trades.profit_factor)}`}
      />
      <Stat
        label="Trades"
        value={String(m.trades.count)}
        sub={`avg hold ${duration(m.trades.avg_holding_time)}`}
      />
    </div>
  );
}

export function MetricList({ m }: { m: Metrics }) {
  const b = m.benchmark;
  const t = m.trades;
  const rows: [string, string][] = [
    ["Initial capital", money(m.initial_capital)],
    ["Final equity", money(m.final_equity)],
    ["Net P&L", money(t.net_pnl)],
    ["Charges paid", money(t.total_charges)],
    ["Volatility (ann.)", pct(m.volatility)],
    ["Calmar", num(m.calmar)],
    ["Time in market", pct(m.time_in_market, 1)],
    ["Expectancy / trade", money(t.expectancy)],
    ["Avg win / loss", `${money(t.avg_win)} / ${money(t.avg_loss)}`],
    ["Largest win / loss", `${money(t.largest_win)} / ${money(t.largest_loss)}`],
    ["Max streaks", `${t.max_consecutive_wins} wins / ${t.max_consecutive_losses} losses`],
    ["Long / short", `${t.long_count} / ${t.short_count}`],
    ["Drawdown peak → trough", `${m.drawdown.peak_date ?? "—"} → ${m.drawdown.trough_date ?? "—"}`],
    ["Recovered", m.drawdown.recovery_date ?? (m.drawdown.max_drawdown_pct < 0 ? "not yet" : "—")],
  ];
  if (b) {
    rows.push(
      ["Excess return", pct(b.excess_return, 2, true)],
      ["Alpha (ann.) / beta", `${pct(b.alpha, 2, true)} / ${num(b.beta)}`],
      ["Correlation", num(b.correlation)],
      ["Benchmark max DD", pct(b.max_drawdown_pct, 1)],
    );
  }
  return (
    <dl className="grid gap-x-8 gap-y-2 text-sm sm:grid-cols-2">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-4 border-b py-1.5">
          <dt className="text-muted-foreground">{k}</dt>
          <dd className="tabular text-right font-medium">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
