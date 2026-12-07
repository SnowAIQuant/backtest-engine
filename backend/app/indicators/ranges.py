"""Rolling highest/lowest and the session opening range."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from app.data.calendar import IST, SESSION_OPEN
from app.data.types import Bar
from app.indicators.base import (
    NAN,
    VALUE,
    Array,
    Context,
    Incremental,
    Params,
    Window,
    column,
    rolling,
)


def highest(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    return {VALUE: rolling(column(bars, source), int(p["period"]), "max")}


def lowest(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    return {VALUE: rolling(column(bars, source), int(p["period"]), "min")}


class HIGHEST(Incremental):
    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.source = source
        self.window = Window(int(p["period"]))

    def update(self, bar: Bar) -> tuple[float, ...]:
        self.window.push(getattr(bar, self.source))
        return (self.window.max(),)


class LOWEST(HIGHEST):
    def update(self, bar: Bar) -> tuple[float, ...]:
        self.window.push(getattr(bar, self.source))
        return (self.window.min(),)


# ---------- Opening range ----------
# A bar starting at s (lasting `tf` minutes) is inside the range if s < open + minutes.
# The range is complete, and its high/low become available, on the first bar whose end
# (s + tf) reaches open + minutes, i.e. at the close of the range's last bar. Before that,
# and on days with no bar inside the range, the outputs are NaN.

_OPEN_MIN = SESSION_OPEN.hour * 60 + SESSION_OPEN.minute


def opening_range(bars: pd.DataFrame, p: Params, source: str, ctx: Context) -> dict[str, Array]:
    minutes, tf = int(p["minutes"]), ctx.timeframe_minutes
    local = bars["ts"].dt.tz_convert(IST)
    start = (local.dt.hour * 60 + local.dt.minute - _OPEN_MIN).to_numpy()
    day = local.dt.date.to_numpy()
    inside = start < minutes
    complete = start + tf >= minutes
    frame = pd.DataFrame(
        {
            "day": day,
            "h": np.where(inside, column(bars, "high"), np.nan),
            "l": np.where(inside, column(bars, "low"), np.nan),
        }
    )
    grouped = frame.groupby("day", sort=False)
    hi = grouped["h"].cummax().to_numpy(dtype=np.float64)
    lo = grouped["l"].cummin().to_numpy(dtype=np.float64)
    # cummax skips NaN but leaves NaN rows as NaN: carry the running value forward per day.
    hi = pd.Series(hi).groupby(day).ffill().to_numpy(dtype=np.float64, copy=True)
    lo = pd.Series(lo).groupby(day).ffill().to_numpy(dtype=np.float64, copy=True)
    hi[~complete] = np.nan
    lo[~complete] = np.nan
    return {"high": hi, "low": lo}


class OPENING_RANGE(Incremental):  # noqa: N801 - mirrors the registry name
    outputs = ("high", "low")

    def __init__(self, p: Params, source: str, ctx: Context) -> None:
        self.minutes, self.tf = int(p["minutes"]), ctx.timeframe_minutes
        self.day: dt.date | None = None
        self.hi = self.lo = NAN

    def update(self, bar: Bar) -> tuple[float, ...]:
        local = bar.ts.astimezone(IST)
        if local.date() != self.day:
            self.day, self.hi, self.lo = local.date(), NAN, NAN
        start = local.hour * 60 + local.minute - _OPEN_MIN
        if start < self.minutes:
            self.hi = bar.high if self.hi != self.hi else max(self.hi, bar.high)
            self.lo = bar.low if self.lo != self.lo else min(self.lo, bar.low)
        if start + self.tf < self.minutes:
            return (NAN, NAN)
        return (self.hi, self.lo)
