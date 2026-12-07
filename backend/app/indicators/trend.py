"""ADX with +DI / -DI (Wilder, TA-Lib conventions).

+DM/-DM and TR are smoothed with a running sum: seeded with the sum of the first
``period - 1`` values (bars 2..period), then ``S = S - S/period + x`` from bar period+1.
DI lines start at bar period+1, DX likewise; ADX is the mean of the first ``period`` DX
values, then Wilder-smoothed, so it starts at bar 2*period.
"""

from __future__ import annotations

import math

import pandas as pd

from app.data.types import Bar
from app.indicators.base import (
    NAN,
    Array,
    Context,
    Incremental,
    Params,
    TrueRange,
    column,
    nan_array,
    true_range,
)


def _directional_move(
    high: float, low: float, prev_high: float, prev_low: float
) -> tuple[float, float]:
    up, down = high - prev_high, prev_low - low
    plus = up if up > 0 and up > down else 0.0
    minus = down if down > 0 and down > up else 0.0
    return plus, minus


class _AdxState:
    def __init__(self, n: int) -> None:
        self.n = n
        self.count = 0  # moves seen (bars after the first)
        self.s_tr = self.s_plus = self.s_minus = 0.0
        self.dx_seed: list[float] = []
        self.adx = NAN

    def step(self, tr: float, plus: float, minus: float) -> tuple[float, float, float]:
        n = self.n
        self.count += 1
        if self.count < n:
            self.s_tr += tr
            self.s_plus += plus
            self.s_minus += minus
            return (NAN, NAN, NAN)
        self.s_tr = self.s_tr - self.s_tr / n + tr
        self.s_plus = self.s_plus - self.s_plus / n + plus
        self.s_minus = self.s_minus - self.s_minus / n + minus
        pdi = 100.0 * self.s_plus / self.s_tr if self.s_tr > 0 else 0.0
        mdi = 100.0 * self.s_minus / self.s_tr if self.s_tr > 0 else 0.0
        total = pdi + mdi
        dx = 100.0 * abs(pdi - mdi) / total if total > 0 else 0.0
        if math.isnan(self.adx):
            self.dx_seed.append(dx)
            if len(self.dx_seed) == n:
                self.adx = sum(self.dx_seed) / n
        else:
            self.adx = (self.adx * (n - 1) + dx) / n
        return (self.adx, pdi, mdi)


def adx(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    n = int(p["period"])
    high, low, close = column(bars, "high"), column(bars, "low"), column(bars, "close")
    tr = true_range(high, low, close)
    out = {k: nan_array(len(close)) for k in ("adx", "plus_di", "minus_di")}
    state = _AdxState(n)
    for i in range(1, len(close)):
        plus, minus = _directional_move(high[i], low[i], high[i - 1], low[i - 1])
        out["adx"][i], out["plus_di"][i], out["minus_di"][i] = state.step(float(tr[i]), plus, minus)
    return out


class ADX(Incremental):
    outputs = ("adx", "plus_di", "minus_di")

    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.state = _AdxState(int(p["period"]))
        self.tr = TrueRange()
        self.prev: Bar | None = None

    def update(self, bar: Bar) -> tuple[float, ...]:
        tr = self.tr.update(bar)
        prev, self.prev = self.prev, bar
        if prev is None:
            return (NAN, NAN, NAN)
        plus, minus = _directional_move(bar.high, bar.low, prev.high, prev.low)
        return self.state.step(tr, plus, minus)
