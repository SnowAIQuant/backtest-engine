"""Position sizing, lot sizes, and session rules (window, entry cut-off, trades per day,
square-off)."""

from __future__ import annotations

import math

from app.engine.models import Position
from app.spec.exits import AtrDistance, PctDistance, PointsDistance, RiskRewardDistance
from app.spec.market import Session
from app.spec.sizing import FixedCapital, FixedQuantity, PercentEquity, RiskPercent
from app.spec.strategy import StrategySpec


def round_to_lot(quantity: float, lot_size: int) -> int:
    """Largest multiple of ``lot_size`` not above ``quantity`` (no fractional shares)."""
    if quantity <= 0 or math.isnan(quantity):
        return 0
    return math.floor(quantity / lot_size + 1e-9) * lot_size


def distance(rule: PctDistance | PointsDistance | AtrDistance, price: float, atr: float) -> float:
    """Absolute price distance of a stop/target/trail rule from ``price``."""
    if isinstance(rule, PctDistance):
        return price * rule.percent / 100
    if isinstance(rule, PointsDistance):
        return rule.points
    return rule.multiple * atr


class RiskManager:
    def __init__(self, spec: StrategySpec) -> None:
        self.spec = spec
        self.intraday = spec.universe.segment == "equity_intraday"
        self.session: Session | None = spec.session
        self.square_off = spec.exit.square_off_time

    # ---- session rules (times are IST "HH:MM", which compare correctly as strings) ----

    def in_window(self, clock: str) -> bool:
        if self.session is None:
            return True
        w = self.session.trading_window
        return w.start <= clock < w.end

    def entry_blocked(self, clock: str, trades_today: int) -> str | None:
        """Why a new entry may not be signalled on a bar starting at ``clock``, or None."""
        if not self.in_window(clock):
            return "outside the trading window"
        if self.session is not None:
            cutoff = self.session.no_new_entries_after
            if cutoff is not None and clock >= cutoff:
                return f"no new entries after {cutoff}"
            limit = self.session.max_trades_per_day
            if limit is not None and trades_today >= limit:
                return f"max {limit} trade(s) per day reached"
        if self.square_off is not None and clock >= self.square_off:
            return f"at/after square-off time {self.square_off}"
        return None

    def must_square_off(self, clock: str) -> bool:
        return self.square_off is not None and clock >= self.square_off

    # ---- sizing ----

    def stop_distance(self, price: float, atr: float) -> float | None:
        rule = self.spec.exit.stop_loss
        return None if rule is None else distance(rule, price, atr)

    def size(self, *, equity: float, price: float, atr: float, lot_size: int) -> int:
        """Shares for a new entry, estimated at ``price`` (the signal bar's close)."""
        s = self.spec.sizing
        if isinstance(s, FixedQuantity):
            raw: float = s.quantity
        elif isinstance(s, FixedCapital):
            raw = s.amount / price
        elif isinstance(s, PercentEquity):
            raw = equity * s.percent / 100 / price
        else:
            assert isinstance(s, RiskPercent)
            stop = self.stop_distance(price, atr)
            raw = equity * s.percent / 100 / stop if stop and stop > 0 else 0
        return round_to_lot(raw, lot_size)

    # ---- protective levels, set when a position opens ----

    def set_levels(self, position: Position, atr: float) -> None:
        """Stop, target and trail measured from the entry fill price. ATR distances use the
        ATR of the signal bar."""
        rules = self.spec.exit
        entry, sign = position.entry_price, position.sign
        stop_dist = None
        if rules.stop_loss is not None:
            stop_dist = distance(rules.stop_loss, entry, atr)
            position.stop = entry - sign * stop_dist
        if rules.target is not None:
            if isinstance(rules.target, RiskRewardDistance):
                assert stop_dist is not None  # guaranteed by spec validation
                target_dist = rules.target.ratio * stop_dist
            else:
                target_dist = distance(rules.target, entry, atr)
            position.target = entry + sign * target_dist
        trail = rules.trailing_stop
        if trail is not None:
            if isinstance(trail, PctDistance):
                position.trail_pct = trail.percent
            else:
                position.trail_distance = distance(trail, entry, atr)
        position.extreme = entry

    def needs_atr(self) -> bool:
        rules = self.spec.exit
        return any(
            isinstance(r, AtrDistance) for r in (rules.stop_loss, rules.target, rules.trailing_stop)
        )
