"""Orders, positions, trades, events and the backtest result."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any, Literal

import pandas as pd

Side = Literal["long", "short"]
FillMode = Literal["next_open", "signal_close"]
ExitReason = Literal[
    "signal",
    "stop_loss",
    "trailing_stop",
    "target",
    "time_exit",
    "square_off",
    "end_of_data",
]

FILL_MODE_LABELS: dict[str, str] = {
    "next_open": "next bar open (default)",
    "signal_close": "SIGNAL-BAR CLOSE (optimistic: assumes you can trade at the close "
    "that produced the signal)",
}


@dataclass
class PendingOrder:
    kind: Literal["entry", "exit"]
    side: Side
    signal_ts: dt.datetime
    signal_day: dt.date
    quantity: int = 0
    reason: ExitReason = "signal"
    atr: float = float("nan")  # ATR on the signal bar, for ATR-based stops/targets


@dataclass
class Position:
    instrument: str
    side: Side
    quantity: int
    entry_ts: dt.datetime
    entry_day: dt.date
    entry_price: float
    entry_charges: float
    stop: float | None = None
    target: float | None = None
    trail_distance: float | None = None  # absolute distance for points/ATR trails
    trail_pct: float | None = None
    extreme: float = 0.0  # best price since entry from completed bars (peak for long)
    bars_held: int = 0

    @property
    def sign(self) -> int:
        return 1 if self.side == "long" else -1

    def trailing_level(self) -> float | None:
        if self.trail_pct is not None:
            return self.extreme * (1 - self.sign * self.trail_pct / 100)
        if self.trail_distance is not None:
            return self.extreme - self.sign * self.trail_distance
        return None


@dataclass(frozen=True)
class Trade:
    instrument: str
    side: Side
    quantity: int
    entry_time: dt.datetime
    entry_price: float
    exit_time: dt.datetime
    exit_price: float
    entry_charges: float
    exit_charges: float
    exit_reason: ExitReason
    bars_held: int

    @property
    def charges(self) -> float:
        return self.entry_charges + self.exit_charges

    @property
    def gross_pnl(self) -> float:
        sign = 1 if self.side == "long" else -1
        return sign * (self.exit_price - self.entry_price) * self.quantity

    @property
    def net_pnl(self) -> float:
        return self.gross_pnl - self.charges

    def as_dict(self) -> dict[str, Any]:
        return {
            "instrument": self.instrument,
            "side": self.side,
            "quantity": self.quantity,
            "entry_time": self.entry_time,
            "entry_price": self.entry_price,
            "exit_time": self.exit_time,
            "exit_price": self.exit_price,
            "charges": self.charges,
            "gross_pnl": self.gross_pnl,
            "net_pnl": self.net_pnl,
            "exit_reason": self.exit_reason,
            "bars_held": self.bars_held,
        }


@dataclass(frozen=True)
class Event:
    ts: dt.datetime
    instrument: str
    kind: str
    message: str

    def __str__(self) -> str:
        return f"{self.ts:%Y-%m-%d %H:%M} UTC {self.instrument:<14} {self.kind:<10} {self.message}"


@dataclass
class BacktestResult:
    strategy: str
    fill_mode: FillMode
    initial_capital: float
    trades: list[Trade]
    equity_curve: pd.DataFrame
    """Columns: ts (UTC), cash, positions_value, equity. One row per timestamp in range."""
    events: list[Event]
    warmup_bars: int
    warnings: list[str] = field(default_factory=list)

    @property
    def final_equity(self) -> float:
        if self.equity_curve.empty:
            return self.initial_capital
        return float(self.equity_curve["equity"].iloc[-1])

    @property
    def total_charges(self) -> float:
        return sum(t.charges for t in self.trades)

    def trades_frame(self) -> pd.DataFrame:
        return pd.DataFrame([t.as_dict() for t in self.trades])

    def summary(self) -> dict[str, Any]:
        equity = self.equity_curve["equity"] if not self.equity_curve.empty else pd.Series([])
        peak = equity.cummax()
        drawdown = float(((equity - peak) / peak).min() * 100) if len(equity) else 0.0
        wins = sum(1 for t in self.trades if t.net_pnl > 0)
        return {
            "strategy": self.strategy,
            "fill_mode": FILL_MODE_LABELS[self.fill_mode],
            "initial_capital": self.initial_capital,
            "final_equity": self.final_equity,
            "total_return_pct": (self.final_equity / self.initial_capital - 1) * 100,
            "trades": len(self.trades),
            "win_rate_pct": (wins / len(self.trades) * 100) if self.trades else 0.0,
            "total_charges": self.total_charges,
            "net_pnl": sum(t.net_pnl for t in self.trades),
            "max_drawdown_pct": drawdown,
        }
