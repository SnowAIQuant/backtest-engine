"""Bar-by-bar evaluation of compiled condition trees.

A ``StrategyState`` belongs to one instrument. Each ``update(bar)`` feeds the bar to every
indicator and appends the values the conditions need to short history buffers; rules are
then evaluated on what has been seen so far. Nothing can read a bar that has not been fed,
so there is no look-ahead by construction.
"""

from __future__ import annotations

import datetime as dt
import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

from app.data.types import Bar
from app.engine.logic import Truth, all_of, any_of, compare, holds, not_
from app.indicators import Incremental
from app.spec.conditions import ComparisonOp

NAN = math.nan


# ---------- operand references ----------


@dataclass(frozen=True, slots=True)
class SeriesRef:
    """Value of series ``index``, ``offset`` bars ago."""

    index: int
    offset: int

    def get(self, state: StrategyState, back: int = 0) -> float:
        buf = state.buffers[self.index]
        k = self.offset + back
        return buf[-1 - k] if len(buf) > k else NAN


@dataclass(frozen=True, slots=True)
class ConstRef:
    value: float

    def get(self, state: StrategyState, back: int = 0) -> float:
        return self.value


Ref = SeriesRef | ConstRef


# ---------- condition nodes ----------


@dataclass(frozen=True, slots=True)
class CompareNode:
    left: Ref
    op: ComparisonOp
    right: Ref

    def evaluate(self, state: StrategyState) -> Truth:
        left, right = self.left.get(state), self.right.get(state)
        if self.op in ("crosses_above", "crosses_below"):
            return compare(self.op, left, right, self.left.get(state, 1), self.right.get(state, 1))
        return compare(self.op, left, right)


@dataclass(frozen=True, slots=True)
class AllNode:
    children: tuple[Node, ...]

    def evaluate(self, state: StrategyState) -> Truth:
        return all_of(c.evaluate(state) for c in self.children)


@dataclass(frozen=True, slots=True)
class AnyNode:
    children: tuple[Node, ...]

    def evaluate(self, state: StrategyState) -> Truth:
        return any_of(c.evaluate(state) for c in self.children)


@dataclass(frozen=True, slots=True)
class NotNode:
    child: Node

    def evaluate(self, state: StrategyState) -> Truth:
        return not_(self.child.evaluate(state))


Node = CompareNode | AllNode | AnyNode | NotNode


# ---------- per-instrument state ----------


@dataclass(frozen=True, slots=True)
class IndicatorFeed:
    """An indicator instance and where each needed output goes: (output position, series)."""

    indicator: Incremental
    targets: tuple[tuple[int, int], ...]


class StrategyState:
    def __init__(
        self,
        feeds: Sequence[IndicatorFeed],
        price_targets: Sequence[tuple[str, int]],
        depths: Sequence[int],
        rules: dict[str, Node],
        named_series: dict[str, int],
    ) -> None:
        self.feeds = tuple(feeds)
        self.price_targets = tuple(price_targets)
        self.buffers: list[deque[float]] = [deque(maxlen=d) for d in depths]
        self.rules = rules
        self.named_series = named_series
        self.bars_seen = 0
        self.last_ts: dt.datetime | None = None

    def update(self, bar: Bar) -> None:
        """Advance by one bar. Bars must arrive in strictly increasing time order."""
        if self.last_ts is not None and bar.ts <= self.last_ts:
            raise ValueError(f"bar at {bar.ts} is not after the previous bar at {self.last_ts}")
        self.last_ts = bar.ts
        for feed in self.feeds:
            outputs = feed.indicator.update(bar)
            for position, series in feed.targets:
                self.buffers[series].append(outputs[position])
        for field, series in self.price_targets:
            self.buffers[series].append(getattr(bar, field))
        self.bars_seen += 1

    def truth(self, rule: str) -> Truth:
        """Three-valued result of a rule on the current bar (None = unknown)."""
        node = self.rules.get(rule)
        return False if node is None else node.evaluate(self)

    def evaluate(self, rule: str) -> bool:
        """Does ``rule`` (e.g. ``"entry.long"``) fire on the current bar? Unknown is false."""
        return holds(self.truth(rule))

    def signals(self) -> dict[str, bool]:
        return {name: self.evaluate(name) for name in self.rules}

    def value(self, name: str) -> float:
        """Current value of a named helper series, e.g. ``"exit.stop_loss.atr"``."""
        buf = self.buffers[self.named_series[name]]
        return buf[-1] if buf else NAN
