"""ATR, Bollinger Bands, Supertrend, Donchian channel."""

from __future__ import annotations

import math

import pandas as pd

from app.data.types import Bar
from app.indicators.base import (
    NAN,
    VALUE,
    Array,
    Context,
    Incremental,
    Params,
    TrueRange,
    Wilder,
    Window,
    column,
    nan_array,
    rolling,
    true_range,
    wilder,
)

# ---------- ATR (Wilder; first value = mean of the first n true ranges, from bar 2) ----------


def _atr(bars: pd.DataFrame, n: int) -> Array:
    tr = true_range(column(bars, "high"), column(bars, "low"), column(bars, "close"))
    return wilder(tr, n, start=1)


def atr(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    return {VALUE: _atr(bars, int(p["period"]))}


class ATR(Incremental):
    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.tr = TrueRange()
        self.avg = Wilder(int(p["period"]))

    def update(self, bar: Bar) -> tuple[float, ...]:
        tr = self.tr.update(bar)
        return (NAN,) if math.isnan(tr) else (self.avg.update(tr),)


# ---------- Bollinger Bands ----------


def bbands(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    n, k = int(p["period"]), float(p["std_dev"])
    x = column(bars, source)
    mid, sd = rolling(x, n, "mean"), rolling(x, n, "std")
    return {"upper": mid + k * sd, "middle": mid, "lower": mid - k * sd}


class BBANDS(Incremental):
    outputs = ("upper", "middle", "lower")

    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.source = source
        self.k = float(p["std_dev"])
        self.window = Window(int(p["period"]))

    def update(self, bar: Bar) -> tuple[float, ...]:
        self.window.push(getattr(bar, self.source))
        mid, sd = self.window.mean(), self.window.std()
        return (mid + self.k * sd, mid, mid - self.k * sd)


# ---------- Supertrend ----------
# up = hl2 - m*ATR, ratcheted up while the previous close stays above it;
# dn = hl2 + m*ATR, ratcheted down while the previous close stays below it.
# The trend starts at +1 and flips when the close crosses the opposite band.


class _SupertrendState:
    def __init__(self, m: float) -> None:
        self.m = m
        self.up = self.dn = self.prev_close = NAN
        self.trend = 1.0

    def step(self, high: float, low: float, close: float, atr_value: float) -> tuple[float, float]:
        if math.isnan(atr_value):
            self.prev_close = close
            return (NAN, NAN)
        hl2 = (high + low) / 2.0
        up, dn = hl2 - self.m * atr_value, hl2 + self.m * atr_value
        if not math.isnan(self.up):
            if self.prev_close > self.up:
                up = max(up, self.up)
            if self.prev_close < self.dn:
                dn = min(dn, self.dn)
            if self.trend < 0 and close > self.dn:
                self.trend = 1.0
            elif self.trend > 0 and close < self.up:
                self.trend = -1.0
        self.up, self.dn, self.prev_close = up, dn, close
        return (up if self.trend > 0 else dn, self.trend)


def supertrend(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    atr_values = _atr(bars, int(p["period"]))
    high, low, close = column(bars, "high"), column(bars, "low"), column(bars, "close")
    state = _SupertrendState(float(p["multiplier"]))
    value, direction = nan_array(len(close)), nan_array(len(close))
    for i in range(len(close)):
        value[i], direction[i] = state.step(high[i], low[i], close[i], float(atr_values[i]))
    return {"value": value, "direction": direction}


class SUPERTREND(Incremental):
    outputs = ("value", "direction")

    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.atr = ATR(p, source, ctx)
        self.state = _SupertrendState(float(p["multiplier"]))

    def update(self, bar: Bar) -> tuple[float, ...]:
        (atr_value,) = self.atr.update(bar)
        return self.state.step(bar.high, bar.low, bar.close, atr_value)


# ---------- Donchian channel ----------


def donchian(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    n = int(p["period"])
    upper = rolling(column(bars, "high"), n, "max")
    lower = rolling(column(bars, "low"), n, "min")
    return {"upper": upper, "middle": (upper + lower) / 2.0, "lower": lower}


class DONCHIAN(Incremental):
    outputs = ("upper", "middle", "lower")

    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        n = int(p["period"])
        self.highs, self.lows = Window(n), Window(n)

    def update(self, bar: Bar) -> tuple[float, ...]:
        self.highs.push(bar.high)
        self.lows.push(bar.low)
        upper, lower = self.highs.max(), self.lows.min()
        return (upper, (upper + lower) / 2.0, lower)


__all__ = ["ATR", "BBANDS", "DONCHIAN", "SUPERTREND", "atr", "bbands", "donchian", "supertrend"]
