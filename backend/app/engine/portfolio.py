"""Cash, open positions, realised/unrealised P&L and equity.

Cash accounting: buying debits cash, selling credits it (a short sale credits the proceeds),
and charges always debit. Equity = cash + sum(signed quantity x mark price). There is no
leverage: a new position's notional plus charges must fit in *buying power* = equity minus
the gross notional of open positions.
"""

from __future__ import annotations

import datetime as dt

from app.engine.models import ExitReason, Position, Trade


class Portfolio:
    def __init__(self, initial_capital: float) -> None:
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.positions: dict[str, Position] = {}
        self.marks: dict[str, float] = {}
        self.trades: list[Trade] = []

    def mark(self, instrument: str, price: float) -> None:
        self.marks[instrument] = price

    @property
    def positions_value(self) -> float:
        return sum(p.sign * p.quantity * self.marks[i] for i, p in self.positions.items())

    @property
    def gross_exposure(self) -> float:
        return sum(p.quantity * self.marks[i] for i, p in self.positions.items())

    @property
    def equity(self) -> float:
        return self.cash + self.positions_value

    @property
    def buying_power(self) -> float:
        return self.equity - self.gross_exposure

    def unrealised_pnl(self, instrument: str) -> float:
        p = self.positions[instrument]
        return p.sign * (self.marks[instrument] - p.entry_price) * p.quantity

    @property
    def realised_pnl(self) -> float:
        return sum(t.net_pnl for t in self.trades)

    def open(self, position: Position) -> None:
        if position.instrument in self.positions:
            raise RuntimeError(f"{position.instrument} already has an open position")
        notional = position.entry_price * position.quantity
        self.cash += -position.sign * notional - position.entry_charges
        self.positions[position.instrument] = position
        self.marks[position.instrument] = position.entry_price

    def close(
        self,
        instrument: str,
        ts: dt.datetime,
        price: float,
        charges: float,
        reason: ExitReason,
    ) -> Trade:
        p = self.positions.pop(instrument)
        self.cash += p.sign * price * p.quantity - charges
        self.marks[instrument] = price
        trade = Trade(
            instrument=instrument,
            side=p.side,
            quantity=p.quantity,
            entry_time=p.entry_ts,
            entry_price=p.entry_price,
            exit_time=ts,
            exit_price=price,
            entry_charges=p.entry_charges,
            exit_charges=charges,
            exit_reason=reason,
            bars_held=p.bars_held,
        )
        self.trades.append(trade)
        return trade
