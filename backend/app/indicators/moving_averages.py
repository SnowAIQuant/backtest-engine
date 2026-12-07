"""SMA, EMA, WMA."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from app.data.types import Bar
from app.indicators.base import (
    VALUE,
    Array,
    Context,
    Incremental,
    Params,
    SeededEma,
    Window,
    column,
    nan_array,
    rolling,
    seeded_ema,
)


def sma(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    return {VALUE: rolling(column(bars, source), int(p["period"]), "mean")}


class SMA(Incremental):
    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.source = source
        self.window = Window(int(p["period"]))

    def update(self, bar: Bar) -> tuple[float, ...]:
        self.window.push(getattr(bar, self.source))
        return (self.window.mean(),)


def ema(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    n = int(p["period"])
    return {VALUE: seeded_ema(column(bars, source), n, 2.0 / (n + 1))}


class EMA(Incremental):
    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        n = int(p["period"])
        self.source = source
        self.ema = SeededEma(n, 2.0 / (n + 1))

    def update(self, bar: Bar) -> tuple[float, ...]:
        return (self.ema.update(getattr(bar, self.source)),)


def _wma_weights(n: int) -> Array:
    return np.arange(1, n + 1, dtype=np.float64)


def wma(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    n = int(p["period"])
    x = column(bars, source)
    out = nan_array(len(x))
    if len(x) >= n:
        w = _wma_weights(n)
        out[n - 1 :] = np.lib.stride_tricks.sliding_window_view(x, n) @ w / w.sum()
    return {VALUE: out}


class WMA(Incremental):
    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.source = source
        self.window = Window(int(p["period"]))
        self.w = _wma_weights(self.window.n)

    def update(self, bar: Bar) -> tuple[float, ...]:
        self.window.push(getattr(bar, self.source))
        if not self.window.full:
            return (math.nan,)
        values = np.fromiter(self.window.values, np.float64, self.window.n)
        return (float(values @ self.w / self.w.sum()),)
