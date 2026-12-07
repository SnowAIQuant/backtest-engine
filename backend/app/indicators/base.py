"""Shared types and building blocks for indicators.

Every indicator has two implementations that must agree (tests enforce it):

- **vectorized**: ``fn(bars, params, source, ctx) -> {output: array}`` over a whole bar frame;
- **incremental**: an ``Incremental`` object whose ``update(bar)`` returns the outputs for
  that bar, one bar at a time, for the event-driven engine.

Outputs are float arrays/tuples; ``NaN`` means "no value yet" (warm-up) or "undefined"
(e.g. a stochastic over a perfectly flat range). Single-output indicators use the output
name ``"value"``.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd

from app.data.types import Bar

Array = npt.NDArray[np.float64]
Params = Mapping[str, float]
NAN = math.nan
VALUE = "value"


@dataclass(frozen=True)
class Context:
    """Run-level facts some indicators need."""

    timeframe_minutes: int = 375


class Incremental(ABC):
    outputs: tuple[str, ...] = (VALUE,)

    @abstractmethod
    def update(self, bar: Bar) -> tuple[float, ...]:
        """Consume the next bar and return this bar's output values (in ``outputs`` order)."""


def column(bars: pd.DataFrame, name: str) -> Array:
    return bars[name].to_numpy(dtype=np.float64, copy=True)


def nan_array(n: int) -> Array:
    return np.full(n, np.nan, dtype=np.float64)


# ---------- vectorized helpers ----------


def rolling(x: Array, n: int, how: str) -> Array:
    """Rolling mean/max/min/std (population) over windows of n ending at each index."""
    out = nan_array(len(x))
    if len(x) < n:
        return out
    win = np.lib.stride_tricks.sliding_window_view(x, n)
    if how == "mean":
        out[n - 1 :] = win.mean(axis=1)
    elif how == "max":
        out[n - 1 :] = win.max(axis=1)
    elif how == "min":
        out[n - 1 :] = win.min(axis=1)
    elif how == "std":
        out[n - 1 :] = win.std(axis=1)
    else:
        raise ValueError(how)
    return out


def seeded_ema(x: Array, n: int, alpha: float, start: int | None = None) -> Array:
    """Recursive average seeded with the mean of the first n values from ``start``
    (default: the first non-NaN value): y = (1 - alpha) * y + alpha * x."""
    out = nan_array(len(x))
    if start is None:
        valid = np.flatnonzero(~np.isnan(x))
        if valid.size == 0:
            return out
        start = int(valid[0])
    seed_at = start + n - 1
    if seed_at >= len(x):
        return out
    y = float(np.mean(x[start : seed_at + 1]))
    out[seed_at] = y
    for i in range(seed_at + 1, len(x)):
        y = (1.0 - alpha) * y + alpha * float(x[i])
        out[i] = y
    return out


def wilder(x: Array, n: int, start: int) -> Array:
    """Wilder smoothing: seed = mean of n values from ``start``; y = (y*(n-1) + x) / n."""
    out = nan_array(len(x))
    seed_at = start + n - 1
    if seed_at >= len(x):
        return out
    y = float(np.mean(x[start : seed_at + 1]))
    out[seed_at] = y
    for i in range(seed_at + 1, len(x)):
        y = (y * (n - 1) + float(x[i])) / n
        out[i] = y
    return out


def true_range(high: Array, low: Array, close: Array) -> Array:
    """True range; index 0 is NaN because it needs the previous close."""
    tr = nan_array(len(close))
    if len(close) > 1:
        prev = close[:-1]
        tr[1:] = np.maximum.reduce(
            [high[1:] - low[1:], np.abs(high[1:] - prev), np.abs(low[1:] - prev)]
        )
    return tr


# ---------- incremental helpers ----------


class Window:
    """Last n values."""

    def __init__(self, n: int) -> None:
        self.n = n
        self.values: deque[float] = deque(maxlen=n)

    def push(self, x: float) -> None:
        self.values.append(x)

    @property
    def full(self) -> bool:
        return len(self.values) == self.n

    def mean(self) -> float:
        return float(np.mean(np.fromiter(self.values, np.float64, self.n))) if self.full else NAN

    def max(self) -> float:
        return max(self.values) if self.full else NAN

    def min(self) -> float:
        return min(self.values) if self.full else NAN

    def std(self) -> float:
        if not self.full:
            return NAN
        return float(np.fromiter(self.values, np.float64, self.n).std())


class SeededEma:
    """Incremental twin of ``seeded_ema``: ignores leading NaNs, seeds with a mean."""

    def __init__(self, n: int, alpha: float) -> None:
        self.n, self.alpha = n, alpha
        self.seed: list[float] = []
        self.y = NAN

    def update(self, x: float) -> float:
        if math.isnan(self.y):
            if math.isnan(x) and not self.seed:
                return NAN
            self.seed.append(x)
            if len(self.seed) < self.n:
                return NAN
            self.y = float(np.mean(np.array(self.seed)))
            return self.y
        self.y = (1.0 - self.alpha) * self.y + self.alpha * x
        return self.y


class Wilder:
    """Incremental twin of ``wilder``."""

    def __init__(self, n: int) -> None:
        self.n = n
        self.seed: list[float] = []
        self.y = NAN

    def update(self, x: float) -> float:
        if math.isnan(self.y):
            self.seed.append(x)
            if len(self.seed) < self.n:
                return NAN
            self.y = float(np.mean(np.array(self.seed)))
            return self.y
        self.y = (self.y * (self.n - 1) + x) / self.n
        return self.y


class TrueRange:
    def __init__(self) -> None:
        self.prev_close = NAN

    def update(self, bar: Bar) -> float:
        prev, self.prev_close = self.prev_close, bar.close
        if math.isnan(prev):
            return NAN
        return max(bar.high - bar.low, abs(bar.high - prev), abs(bar.low - prev))
