"""Trade statistics (on net P&L, i.e. after charges)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from app.engine.models import Trade


@dataclass(frozen=True)
class TradeStats:
    count: int
    wins: int
    losses: int  # net P&L < 0; exactly 0 counts as neither
    win_rate: float | None  # wins / count
    avg_win: float | None
    avg_loss: float | None  # negative
    largest_win: float | None
    largest_loss: float | None
    profit_factor: float | None  # gross profit / gross loss; inf if there are no losses
    expectancy: float | None  # average net P&L per trade (INR)
    max_consecutive_wins: int
    max_consecutive_losses: int
    avg_holding_time: dt.timedelta | None
    avg_bars_held: float | None
    total_charges: float
    gross_pnl: float
    net_pnl: float
    long_count: int
    short_count: int


def _streak(flags: Sequence[bool]) -> int:
    best = run = 0
    for f in flags:
        run = run + 1 if f else 0
        best = max(best, run)
    return best


def trade_stats(trades: Sequence[Trade]) -> TradeStats:
    ordered = sorted(trades, key=lambda t: (t.exit_time, t.entry_time))
    pnl = [t.net_pnl for t in ordered]
    wins = [p for p in pnl if p > 0]
    losses = [p for p in pnl if p < 0]
    n = len(pnl)
    gross_profit, gross_loss = sum(wins), -sum(losses)
    if not n:
        profit_factor = None
    elif gross_loss == 0:
        profit_factor = float("inf") if gross_profit > 0 else None
    else:
        profit_factor = gross_profit / gross_loss
    holding = [t.exit_time - t.entry_time for t in ordered]
    return TradeStats(
        count=n,
        wins=len(wins),
        losses=len(losses),
        win_rate=len(wins) / n if n else None,
        avg_win=sum(wins) / len(wins) if wins else None,
        avg_loss=sum(losses) / len(losses) if losses else None,
        largest_win=max(wins) if wins else None,
        largest_loss=min(losses) if losses else None,
        profit_factor=profit_factor,
        expectancy=sum(pnl) / n if n else None,
        max_consecutive_wins=_streak([p > 0 for p in pnl]),
        max_consecutive_losses=_streak([p < 0 for p in pnl]),
        avg_holding_time=sum(holding, dt.timedelta()) / n if n else None,
        avg_bars_held=sum(t.bars_held for t in ordered) / n if n else None,
        total_charges=sum(t.charges for t in ordered),
        gross_pnl=sum(t.gross_pnl for t in ordered),
        net_pnl=sum(pnl),
        long_count=sum(1 for t in ordered if t.side == "long"),
        short_count=sum(1 for t in ordered if t.side == "short"),
    )
