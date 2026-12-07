"""Plain-text rendering of metrics, for the CLI."""

from __future__ import annotations

import datetime as dt

import pandas as pd

from app.metrics.report import Metrics


def pct(v: float | None, signed: bool = False) -> str:
    if v is None:
        return "n/a"
    return f"{v * 100:+.2f}%" if signed else f"{v * 100:.2f}%"


def num(v: float | None, fmt: str = ",.2f") -> str:
    if v is None:
        return "n/a"
    if v == float("inf"):
        return "inf"
    return format(v, fmt)


def duration(v: dt.timedelta | None) -> str:
    if v is None:
        return "n/a"
    days = v.total_seconds() / 86400
    return f"{days:.1f} days" if days >= 1 else f"{v.total_seconds() / 3600:.1f} hours"


def format_metrics(m: Metrics) -> str:
    d, t = m.drawdown, m.trades
    lines = [
        f"Period          {m.start} .. {m.end} ({m.trading_days} trading days)",
        f"Initial capital {num(m.initial_capital)}",
        f"Final equity    {num(m.final_equity)}",
        f"Total return    {pct(m.total_return, signed=True)}",
        f"CAGR            {pct(m.cagr, signed=True)}",
        f"Volatility      {pct(m.volatility)} (annualised)",
        f"Sharpe          {num(m.sharpe)} (risk-free {pct(m.risk_free_rate)})",
        f"Sortino         {num(m.sortino)}",
        f"Calmar          {num(m.calmar)}",
        f"Max drawdown    {pct(d.max_drawdown_pct)} / {num(d.max_drawdown_value)} "
        f"(peak {d.peak_date}, trough {d.trough_date}, recovered {d.recovery_date or 'not yet'})",
        f"Longest DD      {d.longest_duration_days} days "
        f"({d.longest_duration_periods} trading days)",
        f"Time in market  {pct(m.time_in_market)}",
        f"Trades          {t.count} ({t.long_count} long, {t.short_count} short), "
        f"win rate {pct(t.win_rate)}",
        f"Avg win / loss  {num(t.avg_win)} / {num(t.avg_loss)}",
        f"Profit factor   {num(t.profit_factor)}",
        f"Expectancy      {num(t.expectancy)} per trade",
        f"Max streaks     {t.max_consecutive_wins} wins, {t.max_consecutive_losses} losses",
        f"Avg holding     {duration(t.avg_holding_time)} ({num(t.avg_bars_held, '.1f')} bars)",
        f"Charges         {num(t.total_charges)}",
        f"Net P&L         {num(t.net_pnl)}",
    ]
    b = m.benchmark
    if b is not None:
        lines += [
            "",
            f"Benchmark       {b.name} buy-and-hold",
            f"  Return        {pct(b.total_return, signed=True)} (CAGR {pct(b.cagr, signed=True)})",
            f"  Sharpe        {num(b.sharpe)}",
            f"  Max drawdown  {pct(b.max_drawdown_pct)}",
            f"  Excess return {pct(b.excess_return, signed=True)}",
            f"  Alpha / beta  {pct(b.alpha, signed=True)} a year / {num(b.beta)}"
            f" (correlation {num(b.correlation)})",
        ]
    return "\n".join(lines)


def format_returns_table(table: pd.DataFrame) -> str:
    """Monthly returns in percent, blank where there is no data."""
    if table.empty:
        return "(no returns)"
    shown = (table.astype(float) * 100).map(lambda v: "" if pd.isna(v) else f"{v:+.1f}")
    return shown.to_string()
