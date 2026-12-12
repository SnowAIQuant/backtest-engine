"""Zerodha Kite Connect: historical candles and the instrument list.

Candles are stamped at each bar's open in IST; daily ones are stamped 00:00 IST and moved to the
09:15 session open, like every other source. Long ranges are fetched in chunks, at most
``KITE_REQUESTS_PER_SECOND`` requests per second, retrying transient errors (which include
"too many requests").
"""

from __future__ import annotations

import datetime as dt
import time
from collections.abc import Callable, Iterator
from typing import Any

import pandas as pd

from app.data.calendar import IST, SESSION_OPEN
from app.data.types import empty_bars, normalize_bars

INTERVALS = {
    "1m": "minute",
    "3m": "3minute",
    "5m": "5minute",
    "15m": "15minute",
    "30m": "30minute",
    "1h": "60minute",
    "1d": "day",
}
# Largest date range per historical request, per interval (days).
MAX_DAYS = {
    "minute": 60,
    "3minute": 100,
    "5minute": 100,
    "15minute": 200,
    "30minute": 200,
    "60minute": 400,
    "day": 2000,
}
RETRIES = 3
TRANSIENT = ("NetworkException", "DataException", "GeneralException")
# Two-character series after a dash that are still ordinary shares: trade-to-trade and SME.
# The rest are debt (-GB, -SG, -N1 ...). "BAJAJ-AUTO" and "MCDOWELL-N" aren't series.
SHARE_SERIES = {"BE", "BZ", "SM", "ST"}


def chunks(start: dt.date, end: dt.date, days: int) -> Iterator[tuple[dt.date, dt.date]]:
    """Inclusive date ranges of at most ``days`` days covering start..end."""
    cur = start
    while cur <= end:
        last = min(end, cur + dt.timedelta(days=days - 1))
        yield cur, last
        cur = last + dt.timedelta(days=1)


def is_index(row: dict[str, Any]) -> bool:
    return row.get("segment") == "INDICES"


def is_tradable(row: dict[str, Any]) -> bool:
    """Shares, ETFs and indices; not bonds, treasury bills or exchange test symbols."""
    if is_index(row):
        return True
    symbol = str(row["tradingsymbol"])
    if row.get("instrument_type") != "EQ" or "NSETEST" in symbol:
        return False
    _, dash, series = symbol.rpartition("-")
    return not dash or len(series) != 2 or series in SHARE_SERIES


class KiteSource:
    def __init__(
        self,
        client: Any,
        requests_per_second: float = 3.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.client = client
        self._gap = 1.0 / requests_per_second
        self._sleep, self._clock = sleep, clock
        self._last = -1e9

    def call(self, fn: Callable[..., Any], *args: Any) -> Any:
        for attempt in range(RETRIES + 1):
            wait = self._last + self._gap - self._clock()
            if wait > 0:
                self._sleep(wait)
            self._last = self._clock()
            try:
                return fn(*args)
            except Exception as exc:
                if type(exc).__name__ not in TRANSIENT or attempt == RETRIES:
                    raise
                self._sleep(2**attempt)
        raise AssertionError("unreachable")

    def instruments(self, exchange: str = "NSE") -> list[dict[str, Any]]:
        return [r for r in self.call(self.client.instruments, exchange) if is_tradable(r)]

    def bars(self, token: int, timeframe: str, start: dt.date, end: dt.date) -> pd.DataFrame:
        """Candles of the trading days start..end (inclusive); empty if there are none."""
        interval = INTERVALS[timeframe]
        candles: list[dict[str, Any]] = []
        for a, b in chunks(start, end, MAX_DAYS[interval]):
            candles += self.call(
                self.client.historical_data,
                token,
                dt.datetime.combine(a, dt.time(0, 0)),
                dt.datetime.combine(b, dt.time(23, 59, 59)),
                interval,
            )
        return to_bars(candles, timeframe) if candles else empty_bars()


def to_bars(candles: list[dict[str, Any]], timeframe: str) -> pd.DataFrame:
    ts = pd.DatetimeIndex([pd.Timestamp(c["date"]) for c in candles])
    ts = ts.tz_localize(IST) if ts.tz is None else ts.tz_convert(IST)
    if timeframe == "1d":
        ts = ts.normalize() + pd.Timedelta(hours=SESSION_OPEN.hour, minutes=SESSION_OPEN.minute)
    bars = pd.DataFrame(
        {
            "ts": ts.tz_convert("UTC"),
            "open": [float(c["open"]) for c in candles],
            "high": [float(c["high"]) for c in candles],
            "low": [float(c["low"]) for c in candles],
            "close": [float(c["close"]) for c in candles],
            "volume": [float(c.get("volume") or 0) for c in candles],
        }
    )
    return normalize_bars(bars)
