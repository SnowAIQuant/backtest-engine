"""ExecutionSimulator: fill prices (with slippage), charges, and intrabar protective exits.

Protective exits on a bar, for an open position (long shown; short mirrors):

1. Gap: if the bar *opens* at or beyond the stop (open <= stop), the exit fills at the open,
   not at the stop price. Likewise an open at or beyond the target fills at the open.
2. Otherwise, if low <= stop the stop fills at the stop price; else if high >= target the
   target fills at the target price.
3. If the bar touches both stop and target we cannot know which came first, so we assume
   the **stop** did (conservative).

The effective stop is the tighter of the fixed stop and the trailing stop. The trailing
level is computed from the best price of *completed* bars (and the entry price), never the
current bar's high, since the high might have come after the low. Every fill, including
stops, targets and square-offs, pays slippage against the trade.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.data.types import Bar
from app.engine.charges import ChargesProfile
from app.engine.models import ExitReason, Position
from app.spec.backtest import PctSlippage, Slippage


@dataclass(frozen=True)
class ProtectiveExit:
    price: float  # before slippage
    reason: ExitReason
    note: str


class ExecutionSimulator:
    def __init__(self, slippage: Slippage, charges: ChargesProfile) -> None:
        self.slippage = slippage
        self.charges_profile = charges

    def fill_price(self, price: float, *, buy: bool, tick_size: float) -> float:
        if isinstance(self.slippage, PctSlippage):
            move = price * self.slippage.percent / 100
        else:
            move = self.slippage.ticks * tick_size
        return price + move if buy else price - move

    def charges(self, *, buy: bool, price: float, quantity: int) -> float:
        return self.charges_profile.for_fill(buy=buy, price=price, quantity=quantity).total

    def protective_exit(self, position: Position, bar: Bar) -> ProtectiveExit | None:
        sign = position.sign
        trail = position.trailing_level()
        stop = position.stop
        stop_reason: ExitReason = "stop_loss"
        if trail is not None and (stop is None or sign * trail > sign * stop):
            stop, stop_reason = trail, "trailing_stop"
        target = position.target

        def beyond_stop(price: float) -> bool:
            return stop is not None and sign * price <= sign * stop

        def beyond_target(price: float) -> bool:
            return target is not None and sign * price >= sign * target

        if beyond_stop(bar.open):
            return ProtectiveExit(
                bar.open, stop_reason, f"gap: opened {bar.open:g} beyond stop {stop:g}"
            )
        if beyond_target(bar.open):
            return ProtectiveExit(
                bar.open, "target", f"gap: opened {bar.open:g} beyond target {target:g}"
            )
        adverse, favourable = (bar.low, bar.high) if sign > 0 else (bar.high, bar.low)
        hit_stop, hit_target = beyond_stop(adverse), beyond_target(favourable)
        if hit_stop:
            assert stop is not None
            note = (
                "stop and target both touched in this bar; stop assumed first"
                if hit_target
                else "stop touched"
            )
            return ProtectiveExit(stop, stop_reason, note)
        if hit_target:
            assert target is not None
            return ProtectiveExit(target, "target", "target touched")
        return None

    @staticmethod
    def update_extreme(position: Position, bar: Bar) -> None:
        """After a bar completes, move the trailing reference to its best price."""
        if position.side == "long":
            position.extreme = max(position.extreme, bar.high)
        else:
            position.extreme = min(position.extreme, bar.low)
