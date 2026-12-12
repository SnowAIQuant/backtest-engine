"""Yahoo Finance source (development only: free, delayed, best-effort data).

Yahoo serves prices already adjusted for splits and bonuses (it reports bonuses as splits),
even with ``auto_adjust=False``. To store *raw* prices we undo that using the split list
Yahoo returns: a bar before a split of ratio r is multiplied by r (volume divided by r).
Dividend amounts are split-adjusted by Yahoo in the same way and are un-adjusted too.
Because Yahoo cannot tell a bonus from a split, all such actions are recorded as splits;
the price effect is identical.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from app.data.calendar import IST, SESSION_OPEN
from app.data.sources.base import DataSource, FetchRequest, FetchResult
from app.data.types import CorporateAction, InstrumentInfo, normalize_bars

INTERVALS = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "60m", "1d": "1d"}

INDEX_SYMBOLS: dict[str, tuple[str, str]] = {
    "^NSEI": ("NIFTY50", "NIFTY 50"),
    "^NSEBANK": ("NIFTYBANK", "NIFTY BANK"),
}


def parse_yahoo_symbol(symbol: str) -> InstrumentInfo:
    """``RELIANCE.NS`` -> NSE:RELIANCE (EQ); ``^NSEI`` -> NSE:NIFTY50 (INDEX)."""
    if symbol in INDEX_SYMBOLS:
        code, name = INDEX_SYMBOLS[symbol]
        return InstrumentInfo("NSE", code, "INDEX", name=name)
    base, _, suffix = symbol.upper().rpartition(".")
    if suffix == "NS" and base:
        return InstrumentInfo("NSE", base, "EQ")
    if suffix == "BO" and base:
        return InstrumentInfo("BSE", base, "EQ")
    raise ValueError(
        f"unsupported Yahoo symbol {symbol!r}: use SYMBOL.NS (NSE), SYMBOL.BO (BSE) "
        f"or one of {sorted(INDEX_SYMBOLS)}"
    )


def _download(symbol: str, interval: str, start: dt.date, end: dt.date | None) -> pd.DataFrame:
    import yfinance as yf  # imported lazily so tests and the API never need the network

    history: pd.DataFrame = yf.Ticker(symbol).history(
        interval=interval,
        start=start.isoformat(),
        end=(end + dt.timedelta(days=1)).isoformat() if end else None,
        auto_adjust=False,
        actions=True,
        raise_errors=True,
    )
    return history


class YFinanceSource(DataSource):
    name = "yfinance"
    supported_timeframes = frozenset(INTERVALS)

    def __init__(self, downloader: Any = None) -> None:
        self._download = downloader or _download

    def fetch(self, request: FetchRequest) -> FetchResult:
        self.check_timeframe(request.timeframe)
        info = parse_yahoo_symbol(request.symbol)
        raw = self._download(
            request.symbol, INTERVALS[request.timeframe], request.start, request.end
        )
        if raw.empty:
            raise ValueError(f"Yahoo returned no data for {request.symbol}")
        return FetchResult(info, *_to_raw(raw, request.timeframe), source=self.name)


def _to_raw(history: pd.DataFrame, timeframe: str) -> tuple[pd.DataFrame, list[CorporateAction]]:
    index = pd.DatetimeIndex(history.index)
    index = index.tz_localize(IST) if index.tz is None else index.tz_convert(IST)
    if timeframe == "1d":
        # Yahoo stamps daily bars at local midnight; we use the 09:15 IST session open.
        index = index.normalize() + pd.Timedelta(
            hours=SESSION_OPEN.hour, minutes=SESSION_OPEN.minute
        )
    dates = index.date

    splits = history.get("Stock Splits", pd.Series(0.0, index=history.index)).to_numpy()
    split_events = [(dates[i], float(r)) for i, r in enumerate(splits) if r and r > 0 and r != 1]

    # Factor to undo Yahoo's adjustment: product of all split ratios after each bar's date.
    factor = np.ones(len(history))
    for ex_date, ratio in split_events:
        factor[dates < ex_date] *= ratio

    bars = pd.DataFrame(
        {
            "ts": index.tz_convert("UTC"),
            "open": history["Open"].to_numpy() * factor,
            "high": history["High"].to_numpy() * factor,
            "low": history["Low"].to_numpy() * factor,
            "close": history["Close"].to_numpy() * factor,
            "volume": np.round(history["Volume"].to_numpy() / factor),
        }
    )
    bars = bars.dropna(subset=["open", "high", "low", "close"])

    actions = [
        CorporateAction(ex_date, "split", ratio_new=ratio, ratio_old=1.0)
        for ex_date, ratio in split_events
    ]
    dividends = history.get("Dividends", pd.Series(0.0, index=history.index)).to_numpy()
    for i, amount in enumerate(dividends):
        if amount and amount > 0:
            actions.append(
                CorporateAction(dates[i], "dividend", amount=round(float(amount) * factor[i], 4))
            )
    return normalize_bars(bars), actions


ActionsLoader = Callable[[InstrumentInfo], list[CorporateAction]]

ACTIONS_FROM = dt.date(1995, 1, 1)


def yahoo_actions(info: InstrumentInfo) -> list[CorporateAction]:
    """Full split/dividend history from Yahoo, for sources without corporate actions."""
    if info.segment != "EQ":
        return []
    suffix = {"NSE": "NS", "BSE": "BO"}[info.exchange]
    return (
        YFinanceSource().fetch(FetchRequest(f"{info.symbol}.{suffix}", "1d", ACTIONS_FROM)).actions
    )
