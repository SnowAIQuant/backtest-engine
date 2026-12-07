"""The event loop.

For every bar, in (time, instrument) order from the ``DataHandler``:

1. Safety net: an intraday position still open from an earlier day (the square-off bar was
   missing) is closed at the previous bar's close.
2. A pending order from the previous bar fills at this bar's **open** (``next_open``, the
   default). Intraday entries that would fill on a later day or at/after square-off are
   cancelled.
3. Intraday square-off: on the first bar starting at/after ``square_off_time`` any position
   is closed at that bar's open.
4. Protective exits (gap, stop, target, trailing; see ``execution.py``).
5. Indicators update with the bar; rules are evaluated at its close. Exit signals and the
   time exit queue an exit; entry signals (if flat and the risk rules allow) queue an entry.
   With ``fill_mode="signal_close"`` the order fills immediately at this bar's close instead.
6. After every timestamp the portfolio is marked to the closes and an equity row recorded.

Bars before ``backtest.start_date`` only warm indicators up. Positions still open after the
last bar are closed at the last close (``end_of_data``). One position per instrument; entry
signals are ignored while a position or order is open; if long and short entries fire
together, neither is taken.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

import pandas as pd

from app.data.calendar import IST
from app.data.handler import DataHandler
from app.data.types import Bar, InstrumentInfo
from app.engine.charges import ChargesProfile, get_profile
from app.engine.compiler import compile_strategy
from app.engine.execution import ExecutionSimulator
from app.engine.inputs import instrument_key
from app.engine.models import (
    BacktestResult,
    Event,
    ExitReason,
    FillMode,
    PendingOrder,
    Position,
    Side,
)
from app.engine.portfolio import Portfolio
from app.engine.risk import RiskManager, round_to_lot
from app.engine.runner import StrategyRunner
from app.spec.strategy import StrategySpec


@dataclass
class _Book:
    """Per-instrument bookkeeping."""

    info: InstrumentInfo
    pending: PendingOrder | None = None
    prev_bar: Bar | None = None
    entries_by_day: dict[dt.date, int] = field(default_factory=dict)


class Backtest:
    def __init__(
        self,
        spec: StrategySpec,
        data: Mapping[str, pd.DataFrame],
        instruments: Mapping[str, InstrumentInfo] | None = None,
        *,
        fill_mode: FillMode = "next_open",
        charges: ChargesProfile | None = None,
    ) -> None:
        self.spec = spec
        self.fill_mode = fill_mode
        self.compiled = compile_strategy(spec)
        keys = [instrument_key(i.exchange, i.symbol) for i in spec.universe.instruments]
        missing = [k for k in keys if k not in data]
        if missing:
            raise ValueError(f"no bar data for {', '.join(missing)}")
        instruments = instruments or {}
        self.books = {
            k: _Book(instruments.get(k) or InstrumentInfo(k.split(":")[0], k.split(":")[1], "EQ"))  # type: ignore[arg-type]
            for k in keys
        }
        last_day = spec.backtest.end_date
        self.data = {k: _until(data[k], last_day) for k in keys}
        self.start_ts = pd.Timestamp(spec.backtest.start_date, tz=IST).tz_convert("UTC")
        profile = charges or get_profile(spec.backtest.charges_profile)
        self.warnings = list(self.compiled.warnings)
        if profile.segment not in ("any", spec.universe.segment):
            self.warnings.append(
                f"charges profile {profile.name!r} is for {profile.segment}, "
                f"but the strategy trades {spec.universe.segment}"
            )
        for key, bars in self.data.items():
            warm = int((bars["ts"] < self.start_ts).sum())
            needed = self.compiled.warmup_bars - 1  # the start bar itself is the last one
            if warm < needed:
                self.warnings.append(
                    f"{key}: only {warm} bar(s) before start_date but warm-up needs "
                    f"{needed}; indicators warm up inside the test period"
                )
        self.risk = RiskManager(spec)
        self.execution = ExecutionSimulator(spec.backtest.slippage, profile)
        self.portfolio = Portfolio(spec.backtest.initial_capital)
        self.runner = StrategyRunner(self.compiled, keys)
        self.events: list[Event] = []
        self.equity_rows: list[dict[str, object]] = []

    # ------------------------------------------------------------------ main loop

    def run(self, on_progress: Callable[[float], None] | None = None) -> BacktestResult:
        """Run to the end. ``on_progress(fraction)`` is called every ~1% of bars; it may
        raise to abort the run (e.g. on a timeout)."""
        handler = DataHandler(self.data)
        total = sum(len(frame) for frame in self.data.values())
        step = max(total // 100, 1)
        current: dt.datetime | None = None
        for n, bar in enumerate(handler.stream(), start=1):
            if current is not None and bar.ts != current:
                self._record_equity(current)
            current = bar.ts
            self._on_bar(self.books[bar.instrument], bar)
            if on_progress is not None and n % step == 0:
                on_progress(n / total)
        self._finish(current)
        return BacktestResult(
            strategy=self.spec.metadata.name,
            fill_mode=self.fill_mode,
            initial_capital=self.spec.backtest.initial_capital,
            trades=self.portfolio.trades,
            equity_curve=pd.DataFrame(
                self.equity_rows, columns=["ts", "cash", "positions_value", "equity"]
            ),
            events=self.events,
            warmup_bars=self.compiled.warmup_bars,
            warnings=self.warnings,
        )

    def _on_bar(self, book: _Book, bar: Bar) -> None:
        key = bar.instrument
        local = bar.ts.astimezone(IST)
        clock, day = f"{local:%H:%M}", local.date()
        position = self.portfolio.positions.get(key)

        # 1. intraday safety net: never carry a position overnight
        if self.risk.intraday and position and position.entry_day != day and book.prev_bar:
            prev = book.prev_bar
            self._exit(
                book,
                prev,
                prev.close,
                "square_off",
                "no bar at square-off time; closed at the day's last close",
            )

        # 2. pending order fills at this bar's open
        if book.pending is not None:
            self._fill_pending(book, bar, clock, day)

        # 3. intraday square-off at this bar's open
        if (
            self.risk.intraday
            and key in self.portfolio.positions
            and self.risk.must_square_off(clock)
        ):
            self._exit(book, bar, bar.open, "square_off", f"square-off time {self.risk.square_off}")

        # 4. protective exits within the bar
        position = self.portfolio.positions.get(key)
        if position is not None:
            hit = self.execution.protective_exit(position, bar)
            if hit is not None:
                self._exit(book, bar, hit.price, hit.reason, hit.note)

        # 5. indicators, then rules at the close
        self.runner.on_bar(bar)
        position = self.portfolio.positions.get(key)
        if position is not None:
            position.bars_held += 1
            self.execution.update_extreme(position, bar)
        self.portfolio.mark(key, bar.close)
        if bar.ts >= self.start_ts and not (
            self.risk.intraday and self.risk.must_square_off(clock)
        ):
            self._signals(book, bar, clock, day)
        book.prev_bar = bar

    # ------------------------------------------------------------------ signals

    def _signals(self, book: _Book, bar: Bar, clock: str, day: dt.date) -> None:
        key = bar.instrument
        position = self.portfolio.positions.get(key)
        if book.pending is not None:
            return
        if position is not None:
            reason: ExitReason | None = None
            if self.risk.in_window(clock) and self.runner.fires(key, f"exit.{position.side}"):
                reason = "signal"
            else:
                time_exit = self.spec.exit.time_exit
                if time_exit is not None and position.bars_held >= time_exit.bars:
                    reason = "time_exit"
            if reason is not None:
                self._order(
                    book, bar, day, PendingOrder("exit", position.side, bar.ts, day, reason=reason)
                )
            return

        long_ = self.runner.fires(key, "entry.long")
        short = self.runner.fires(key, "entry.short")
        if not (long_ or short):
            return
        if long_ and short:
            self._log(bar, "skip", "long and short entries fired together; neither taken")
            return
        side: Side = "long" if long_ else "short"
        blocked = self.risk.entry_blocked(clock, book.entries_by_day.get(day, 0))
        if blocked:
            self._log(bar, "skip", f"{side} entry signal ignored: {blocked}")
            return
        atr = self.runner.exit_atr(key)
        if self.risk.needs_atr() and atr != atr:
            self._log(bar, "skip", f"{side} entry signal ignored: ATR for exits not warmed up")
            return
        qty = self.risk.size(
            equity=self.portfolio.equity, price=bar.close, atr=atr, lot_size=book.info.lot_size
        )
        if qty <= 0:
            self._log(
                bar,
                "skip",
                f"{side} entry signal ignored: size rounds to 0 (lot size {book.info.lot_size})",
            )
            return
        self._log(bar, "signal", f"{side} entry, {qty} shares")
        self._order(book, bar, day, PendingOrder("entry", side, bar.ts, day, quantity=qty, atr=atr))

    def _order(self, book: _Book, bar: Bar, day: dt.date, order: PendingOrder) -> None:
        if self.fill_mode == "signal_close":
            book.pending = order
            self._fill_pending(book, bar, None, day, at_close=True)
        else:
            book.pending = order
            if order.kind == "exit":
                self._log(bar, "signal", f"exit {order.side} ({order.reason}); fills next open")

    # ------------------------------------------------------------------ fills

    def _fill_pending(
        self, book: _Book, bar: Bar, clock: str | None, day: dt.date, *, at_close: bool = False
    ) -> None:
        order, book.pending = book.pending, None
        assert order is not None
        price = bar.close if at_close else bar.open
        if order.kind == "exit":
            self._exit(
                book,
                bar,
                price,
                order.reason,
                "signal exit" if order.reason == "signal" else order.reason,
            )
            return
        if not at_close and self.risk.intraday:
            assert clock is not None
            if day != order.signal_day or self.risk.must_square_off(clock):
                self._log(
                    bar,
                    "cancel",
                    f"{order.side} entry cancelled: would fill after the session's square-off",
                )
                return
        self._enter(book, bar, order, price)

    def _enter(self, book: _Book, bar: Bar, order: PendingOrder, raw_price: float) -> None:
        info = book.info
        buy = order.side == "long"
        price = self.execution.fill_price(raw_price, buy=buy, tick_size=info.tick_size)
        qty = order.quantity
        power = self.portfolio.buying_power
        affordable = round_to_lot(min(qty, power / price), info.lot_size)
        while (
            affordable > 0
            and affordable * price
            + self.execution.charges(buy=buy, price=price, quantity=affordable)
            > power
        ):
            affordable -= info.lot_size
        if affordable < qty:
            self._log(
                bar,
                "resize",
                f"{order.side} entry cut from {qty} to {affordable} shares: "
                f"buying power {power:.2f}",
            )
            qty = affordable
        if qty <= 0:
            self._log(bar, "cancel", f"{order.side} entry cancelled: not enough buying power")
            return
        charges = self.execution.charges(buy=buy, price=price, quantity=qty)
        local_day = bar.ts.astimezone(IST).date()
        position = Position(bar.instrument, order.side, qty, bar.ts, local_day, price, charges)
        self.risk.set_levels(position, order.atr)
        self.portfolio.open(position)
        book.entries_by_day[local_day] = book.entries_by_day.get(local_day, 0) + 1
        levels = ", ".join(
            f"{n} {v:.2f}"
            for n, v in (("stop", position.stop), ("target", position.target))
            if v is not None
        )
        self._log(
            bar,
            "fill",
            f"{order.side} entry {qty} @ {price:.2f}, charges {charges:.2f}"
            + (f" ({levels})" if levels else ""),
        )

    def _exit(self, book: _Book, bar: Bar, raw_price: float, reason: ExitReason, note: str) -> None:
        position = self.portfolio.positions.get(bar.instrument)
        if position is None:
            return
        buy = position.side == "short"
        price = self.execution.fill_price(raw_price, buy=buy, tick_size=book.info.tick_size)
        charges = self.execution.charges(buy=buy, price=price, quantity=position.quantity)
        trade = self.portfolio.close(bar.instrument, bar.ts, price, charges, reason)
        self._log(
            bar,
            "exit",
            f"{position.side} {position.quantity} @ {price:.2f} ({reason}: {note}), "
            f"net P&L {trade.net_pnl:.2f}",
        )

    # ------------------------------------------------------------------ bookkeeping

    def _record_equity(self, ts: dt.datetime) -> None:
        if ts < self.start_ts:
            return
        p = self.portfolio
        self.equity_rows.append(
            {
                "ts": pd.Timestamp(ts),
                "cash": p.cash,
                "positions_value": p.positions_value,
                "equity": p.equity,
            }
        )

    def _finish(self, last_ts: dt.datetime | None) -> None:
        for book in self.books.values():
            bar = book.prev_bar
            if bar is None:
                continue
            if book.pending is not None:
                self._log(bar, "cancel", f"{book.pending.kind} order unfilled: no more data")
                book.pending = None
            if bar.instrument in self.portfolio.positions:
                self._exit(
                    book, bar, bar.close, "end_of_data", "closed at the last available close"
                )
        if last_ts is not None:
            if self.equity_rows and self.equity_rows[-1]["ts"] == pd.Timestamp(last_ts):
                self.equity_rows.pop()
            self._record_equity(last_ts)

    def _log(self, bar: Bar, kind: str, message: str) -> None:
        self.events.append(Event(bar.ts, bar.instrument, kind, message))


def _until(bars: pd.DataFrame, last_day: dt.date) -> pd.DataFrame:
    """Drop bars after ``last_day`` (IST)."""
    end = pd.Timestamp(last_day, tz=IST) + pd.Timedelta(days=1)
    return bars[bars["ts"] < end.tz_convert("UTC")].reset_index(drop=True)


def run_backtest(
    spec: StrategySpec,
    data: Mapping[str, pd.DataFrame],
    instruments: Mapping[str, InstrumentInfo] | None = None,
    *,
    fill_mode: FillMode = "next_open",
    charges: ChargesProfile | None = None,
    on_progress: Callable[[float], None] | None = None,
) -> BacktestResult:
    """Run ``spec`` over ``data`` (bar frames keyed ``EXCHANGE:SYMBOL``)."""
    backtest = Backtest(spec, data, instruments, fill_mode=fill_mode, charges=charges)
    return backtest.run(on_progress)
