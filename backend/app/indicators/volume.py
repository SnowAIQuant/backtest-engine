"""OBV and session VWAP."""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
import numpy.typing as npt
import pandas as pd

from app.data.calendar import IST
from app.data.types import Bar
from app.indicators.base import NAN, VALUE, Array, Context, Incremental, Params, column


def obv(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    close, volume = column(bars, "close"), column(bars, "volume")
    if len(close) == 0:
        return {VALUE: close}
    sign = np.zeros(len(close))
    sign[1:] = np.sign(np.diff(close))
    signed = sign * volume
    signed[0] = volume[0]
    return {VALUE: np.cumsum(signed)}


class OBV(Incremental):
    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.total = NAN
        self.prev_close = NAN

    def update(self, bar: Bar) -> tuple[float, ...]:
        if math.isnan(self.total):
            self.total = bar.volume
        elif bar.close > self.prev_close:
            self.total += bar.volume
        elif bar.close < self.prev_close:
            self.total -= bar.volume
        self.prev_close = bar.close
        return (self.total,)


def _session_keys(bars: pd.DataFrame) -> npt.NDArray[np.object_]:
    return np.asarray(bars["ts"].dt.tz_convert(IST).dt.date, dtype=object)


def vwap(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    typical = (column(bars, "high") + column(bars, "low") + column(bars, "close")) / 3.0
    volume = column(bars, "volume")
    frame = pd.DataFrame({"day": _session_keys(bars), "pv": typical * volume, "v": volume})
    cum = frame.groupby("day", sort=False)[["pv", "v"]].cumsum()
    v = cum["v"].to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where(v > 0, cum["pv"].to_numpy() / v, np.nan)
    return {VALUE: out.astype(np.float64)}


class VWAP(Incremental):
    """Resets at the first bar of each IST trading day. Undefined while volume is zero
    (e.g. index series, which carry no volume)."""

    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.day: dt.date | None = None
        self.pv = self.v = 0.0

    def update(self, bar: Bar) -> tuple[float, ...]:
        day = bar.ts.astimezone(IST).date()
        if day != self.day:
            self.day, self.pv, self.v = day, 0.0, 0.0
        typical = (bar.high + bar.low + bar.close) / 3.0
        self.pv += typical * bar.volume
        self.v += bar.volume
        return (self.pv / self.v if self.v > 0 else NAN,)
