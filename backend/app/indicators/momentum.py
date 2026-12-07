"""RSI, MACD, Stochastic, percent change."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from app.data.types import Bar
from app.indicators.base import (
    NAN,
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

# ---------- RSI (Wilder) ----------


def _rsi_value(gain: float, loss: float) -> float:
    total = gain + loss
    return 100.0 * gain / total if total > 0 else NAN  # flat: undefined


def rsi(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    n = int(p["period"])
    x = column(bars, source)
    out = nan_array(len(x))
    if len(x) <= n:
        return {VALUE: out}
    change = np.diff(x)
    gains, losses = np.clip(change, 0, None), np.clip(-change, 0, None)
    g, l_ = float(np.mean(gains[:n])), float(np.mean(losses[:n]))
    out[n] = _rsi_value(g, l_)
    for i in range(n, len(change)):
        g = (g * (n - 1) + float(gains[i])) / n
        l_ = (l_ * (n - 1) + float(losses[i])) / n
        out[i + 1] = _rsi_value(g, l_)
    return {VALUE: out}


class RSI(Incremental):
    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.n = int(p["period"])
        self.source = source
        self.prev = NAN
        self.gains: list[float] = []
        self.losses: list[float] = []
        self.g = self.l_ = NAN

    def update(self, bar: Bar) -> tuple[float, ...]:
        x = getattr(bar, self.source)
        prev, self.prev = self.prev, x
        if math.isnan(prev):
            return (NAN,)
        change = x - prev
        gain, loss = max(change, 0.0), max(-change, 0.0)
        if math.isnan(self.g):
            self.gains.append(gain)
            self.losses.append(loss)
            if len(self.gains) < self.n:
                return (NAN,)
            self.g = float(np.mean(np.array(self.gains)))
            self.l_ = float(np.mean(np.array(self.losses)))
        else:
            self.g = (self.g * (self.n - 1) + gain) / self.n
            self.l_ = (self.l_ * (self.n - 1) + loss) / self.n
        return (_rsi_value(self.g, self.l_),)


# ---------- MACD ----------
# TA-Lib alignment: both EMAs produce their first value on bar `slow`; the fast EMA is
# seeded with the mean of the `fast` closes ending there (not of the first `fast` closes).


def macd(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    fast, slow, sig = int(p["fast"]), int(p["slow"]), int(p["signal"])
    x = column(bars, source)
    slow_ema = seeded_ema(x, slow, 2.0 / (slow + 1), start=0)
    fast_ema = seeded_ema(x, fast, 2.0 / (fast + 1), start=slow - fast)
    line = fast_ema - slow_ema
    signal = seeded_ema(line, sig, 2.0 / (sig + 1))
    return {"macd": line, "signal": signal, "histogram": line - signal}


class MACD(Incremental):
    outputs = ("macd", "signal", "histogram")

    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.fast, self.slow = int(p["fast"]), int(p["slow"])
        sig = int(p["signal"])
        self.source = source
        self.seen: list[float] = []
        self.fast_y = self.slow_y = NAN
        self.a_fast, self.a_slow = 2.0 / (self.fast + 1), 2.0 / (self.slow + 1)
        self.signal = SeededEma(sig, 2.0 / (sig + 1))

    def update(self, bar: Bar) -> tuple[float, ...]:
        x = getattr(bar, self.source)
        if math.isnan(self.slow_y):
            self.seen.append(x)
            if len(self.seen) < self.slow:
                self.signal.update(NAN)
                return (NAN, NAN, NAN)
            arr = np.array(self.seen)
            self.slow_y = float(np.mean(arr))
            self.fast_y = float(np.mean(arr[-self.fast :]))
            self.seen = []
        else:
            self.slow_y = (1.0 - self.a_slow) * self.slow_y + self.a_slow * x
            self.fast_y = (1.0 - self.a_fast) * self.fast_y + self.a_fast * x
        line = self.fast_y - self.slow_y
        signal = self.signal.update(line)
        return (line, signal, line - signal)


# ---------- Stochastic ----------


def _fast_k(close: float, hh: float, ll: float) -> float:
    rng = hh - ll
    return 100.0 * (close - ll) / rng if rng > 0 else NAN  # flat range: undefined


def stoch(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    kp, ks, dp = int(p["k_period"]), int(p["k_smooth"]), int(p["d_period"])
    high, low, close = column(bars, "high"), column(bars, "low"), column(bars, "close")
    hh, ll = rolling(high, kp, "max"), rolling(low, kp, "min")
    rng = hh - ll
    with np.errstate(invalid="ignore", divide="ignore"):
        fast_k = np.where(rng > 0, 100.0 * (close - ll) / rng, np.nan)
    k = _rolling_mean_after(fast_k, ks, kp - 1)
    d = _rolling_mean_after(k, dp, kp + ks - 2)
    return {"k": k, "d": d}


def _rolling_mean_after(x: Array, n: int, start: int) -> Array:
    """Rolling mean of n, only over the part of x from ``start`` (earlier values are warm-up)."""
    out = nan_array(len(x))
    if start < len(x):
        out[start:] = _rolling_nan_mean(x[start:], n)
    return out


def _rolling_nan_mean(x: Array, n: int) -> Array:
    return rolling(x, n, "mean")  # NaN inside a window propagates: undefined in, undefined out


class STOCH(Incremental):
    outputs = ("k", "d")

    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        kp, ks, dp = int(p["k_period"]), int(p["k_smooth"]), int(p["d_period"])
        self.highs, self.lows = Window(kp), Window(kp)
        self.fast_k, self.k = Window(ks), Window(dp)

    def update(self, bar: Bar) -> tuple[float, ...]:
        self.highs.push(bar.high)
        self.lows.push(bar.low)
        if not self.highs.full:
            return (NAN, NAN)
        self.fast_k.push(_fast_k(bar.close, self.highs.max(), self.lows.min()))
        if not self.fast_k.full:
            return (NAN, NAN)
        k = self.fast_k.mean()
        self.k.push(k)
        return (k, self.k.mean() if self.k.full else NAN)


# ---------- Percent change ----------


def pct_change(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    n = int(p["period"])
    x = column(bars, source)
    out = nan_array(len(x))
    if len(x) > n:
        base = x[:-n]
        with np.errstate(invalid="ignore", divide="ignore"):
            out[n:] = np.where(base != 0, 100.0 * (x[n:] / base - 1.0), np.nan)
    return {VALUE: out}


class PCT_CHANGE(Incremental):  # noqa: N801 - mirrors the registry name
    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.source = source
        self.window = Window(int(p["period"]) + 1)

    def update(self, bar: Bar) -> tuple[float, ...]:
        self.window.push(getattr(bar, self.source))
        if not self.window.full:
            return (NAN,)
        base = self.window.values[0]
        return (100.0 * (self.window.values[-1] / base - 1.0) if base != 0 else NAN,)
