"""Zerodha Kite Connect historical candles (needs a Kite Connect subscription).

Kite returns raw (unadjusted) OHLCV stamped at each bar's open in IST, which is what the
``ohlcv`` table stores; daily candles are stamped 00:00 IST and moved to the 09:15 session
open like every other source. Kite has no corporate-action feed: splits and dividends come
from another source (``ingest --actions-from yahoo``).

Long ranges are fetched in chunks no larger than Kite allows per interval, at most
``KITE_REQUESTS_PER_SECOND`` requests per second, retrying transient errors.
"""

from __future__ import annotations

import datetime as dt
import time
from collections.abc import Callable, Iterator
from typing import Any

import pandas as pd

from app.data.calendar import IST, SESSION_OPEN
from app.data.sources.base import DataSource, FetchRequest, FetchResult
from app.data.types import InstrumentInfo, normalize_bars

INTERVALS = {
    "1m": "minute",
    "3m": "3minute",
    "5m": "5minute",
    "15m": "15minute",
    "30m": "30minute",
    "1h": "60minute",
    "1d": "day",
}
# Largest date range Kite serves in one historical request, per interval (days).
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


def split_symbol(symbol: str) -> tuple[str, str]:
    """``NSE:RELIANCE`` -> (NSE, RELIANCE); a bare symbol is NSE."""
    exchange, sep, name = symbol.strip().partition(":")
    return (exchange.upper(), name.strip()) if sep else ("NSE", exchange.upper())


def chunks(start: dt.date, end: dt.date, days: int) -> Iterator[tuple[dt.date, dt.date]]:
    """Inclusive date ranges of at most ``days`` days covering start..end."""
    cur = start
    while cur <= end:
        last = min(end, cur + dt.timedelta(days=days - 1))
        yield cur, last
        cur = last + dt.timedelta(days=1)


def instrument_info(row: dict[str, Any]) -> InstrumentInfo:
    index = row.get("segment") == "INDICES"
    symbol = str(row["tradingsymbol"])
    return InstrumentInfo(
        exchange=row["exchange"],
        # indices: "NIFTY 50" -> NIFTY50, the same code the yfinance source uses
        symbol=symbol.replace(" ", "") if index else symbol,
        segment="INDEX" if index else "EQ",
        name=str(row.get("name") or symbol),
        tick_size=float(row.get("tick_size") or 0.05),
        lot_size=int(row.get("lot_size") or 1),
    )


class KiteSource(DataSource):
    name = "kite"
    supported_timeframes = frozenset(INTERVALS)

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
        self._instruments: dict[str, list[dict[str, Any]]] = {}

    def _call(self, fn: Callable[..., Any], *args: Any) -> Any:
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

    def find(self, symbol: str) -> dict[str, Any]:
        exchange, name = split_symbol(symbol)
        if exchange not in self._instruments:
            self._instruments[exchange] = self._call(self.client.instruments, exchange)
        want = name.replace(" ", "").upper()
        rows = [
            r
            for r in self._instruments[exchange]
            if str(r["tradingsymbol"]).replace(" ", "").upper() == want
            and (r.get("segment") == "INDICES" or r.get("instrument_type") == "EQ")
        ]
        if not rows:
            raise LookupError(f"{exchange}:{name} is not an equity or index on Kite")
        return rows[0]

    def fetch(self, request: FetchRequest) -> FetchResult:
        self.check_timeframe(request.timeframe)
        row = self.find(request.symbol)
        interval = INTERVALS[request.timeframe]
        end = request.end or dt.datetime.now(IST).date()
        candles: list[dict[str, Any]] = []
        for a, b in chunks(request.start, end, MAX_DAYS[interval]):
            candles += self._call(
                self.client.historical_data,
                row["instrument_token"],
                dt.datetime.combine(a, dt.time(0, 0)),
                dt.datetime.combine(b, dt.time(23, 59, 59)),
                interval,
            )
        if not candles:
            raise ValueError(f"Kite returned no {request.timeframe} bars for {request.symbol}")
        return FetchResult(
            instrument_info(row), to_bars(candles, request.timeframe), source=self.name
        )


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
