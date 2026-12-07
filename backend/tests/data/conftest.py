"""Fixtures and builders for the data-layer tests. No network access."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Sequence
from pathlib import Path

import pandas as pd
import pytest

from app.data.calendar import IST, TradingCalendar, load_calendar

FIXTURES = Path(__file__).with_name("fixtures")


@pytest.fixture
def calendar() -> TradingCalendar:
    return load_calendar(FIXTURES / "test_calendar.csv")


def ist(text: str) -> pd.Timestamp:
    """'2024-03-26 09:15' (IST) -> UTC Timestamp."""
    return pd.Timestamp(text, tz=IST).tz_convert("UTC")


def make_bars(rows: Sequence[tuple[str, float, float, float, float, float]]) -> pd.DataFrame:
    """Rows of (IST time, open, high, low, close, volume) -> a normalised bar frame."""
    return pd.DataFrame(
        {
            "ts": [ist(r[0]) for r in rows],
            "open": [float(r[1]) for r in rows],
            "high": [float(r[2]) for r in rows],
            "low": [float(r[3]) for r in rows],
            "close": [float(r[4]) for r in rows],
            "volume": [float(r[5]) for r in rows],
        }
    )


def flat_bars(start_ist: str, n: int, minutes: int, price: float = 100.0) -> pd.DataFrame:
    """n consecutive bars every `minutes` from start, price rising by 1 each bar."""
    start = ist(start_ist)
    rows = []
    for i in range(n):
        p = price + i
        rows.append((start + pd.Timedelta(minutes=minutes * i), p, p + 1, p - 1, p + 0.5, 10.0))
    return pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])


def daily(days: list[str], price: float = 100.0) -> pd.DataFrame:
    return make_bars([(f"{d} 09:15", price, price + 2, price - 2, price + 1, 1000) for d in days])


@pytest.fixture
def trading_days_march() -> Iterator[list[dt.date]]:
    yield [dt.date(2024, 3, d) for d in (20, 21, 22, 26, 27)]
