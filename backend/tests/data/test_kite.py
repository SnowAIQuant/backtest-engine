"""Kite candles and instrument list, against a fake client (no network)."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pandas as pd
import pytest

from app.data.calendar import IST
from app.data.sources.kite_auth import last_expiry
from app.data.sources.kite_source import KiteSource, chunks, is_tradable


def row(symbol: str, token: int, name: str = "", **more: Any) -> dict[str, Any]:
    return {
        "instrument_token": token,
        "tradingsymbol": symbol,
        "name": name or symbol,
        "exchange": "NSE",
        "segment": "NSE",
        "instrument_type": "EQ",
        "tick_size": 0.05,
        "lot_size": 1,
        **more,
    }


INSTRUMENTS = [
    row("RELIANCE", 738561, "RELIANCE INDUSTRIES", tick_size=0.1),
    row("BAJAJ-AUTO", 2, "BAJAJ AUTO"),
    row("SMALLCO-SM", 3, "SMALL COMPANY"),
    row("NIFTY 50", 256265, segment="INDICES", tick_size=0.0, lot_size=0),
    row("738GS2033-GS", 4, "GOVT BOND"),
    row("SGBJUN28-GB", 5, "GOLD BOND"),
]


class NetworkException(Exception):  # noqa: N818 (named like kiteconnect's transient error)
    pass


class FakeKite:
    """Candles with a close of ``price`` on every weekday; ``scale`` is what Kite applies to the
    whole history after a split."""

    def __init__(self, fail_first: int = 0) -> None:
        self.calls: list[tuple[int, dt.datetime, dt.datetime, str]] = []
        self.fail_first = fail_first
        self.listed = 0
        self.scale = 1.0
        self.quotes: list[list[str]] = []

    def instruments(self, exchange: str) -> list[dict[str, Any]]:
        self.listed += 1
        return INSTRUMENTS

    def quote(self, names: list[str]) -> dict[str, Any]:
        self.quotes.append(names)
        at = dt.datetime(2024, 6, 12, 11, 0)
        ohlc = {"open": 100.0, "high": 103.0, "low": 99.0, "close": 100.0}
        q = {"last_price": 102.0, "ohlc": ohlc, "volume": 5000, "last_trade_time": at}
        return {n: q for n in names}

    def historical_data(
        self, token: int, start: dt.datetime, end: dt.datetime, interval: str
    ) -> list[dict[str, Any]]:
        if self.fail_first:
            self.fail_first -= 1
            raise NetworkException("timeout")
        self.calls.append((token, start, end, interval))
        days = pd.date_range(start.date(), end.date(), freq="B")
        if interval == "day":  # Kite stamps daily candles at midnight IST
            stamps = [d.tz_localize(IST) for d in days]
        else:
            stamps = [d.tz_localize(IST) + pd.Timedelta(hours=9, minutes=15) for d in days]
        k = self.scale
        return [
            {"date": s.to_pydatetime(), "open": 100.0 * k, "high": 101.0 * k, "low": 99.0 * k,
             "close": 100.5 * k, "volume": 1000}
            for s in stamps
        ]  # fmt: skip


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.now += s

    def __call__(self) -> float:
        return self.now


def source(client: FakeKite, clock: Clock | None = None) -> KiteSource:
    c = clock or Clock()
    return KiteSource(client, requests_per_second=3, sleep=c.sleep, clock=c)


def test_chunks_cover_the_range_without_overlap() -> None:
    parts = list(chunks(dt.date(2020, 1, 1), dt.date(2020, 12, 31), 100))
    assert parts[0] == (dt.date(2020, 1, 1), dt.date(2020, 4, 9))
    assert parts[-1][1] == dt.date(2020, 12, 31)
    assert all(b - a <= dt.timedelta(days=99) for a, b in parts)
    assert all(parts[i][1] + dt.timedelta(days=1) == parts[i + 1][0] for i in range(len(parts) - 1))


def test_only_shares_and_indices_are_listed() -> None:
    listed = [r["tradingsymbol"] for r in source(FakeKite()).instruments()]
    assert listed == ["RELIANCE", "BAJAJ-AUTO", "SMALLCO-SM", "NIFTY 50"]
    assert is_tradable(row("MCDOWELL-N", 1)) and not is_tradable(row("011NSETEST", 1))


def test_bars_are_stamped_at_their_open() -> None:
    kite = FakeKite()
    daily = source(kite).bars(738561, "1d", dt.date(2024, 1, 1), dt.date(2024, 1, 5))
    assert len(daily) == 5 and kite.calls[0][3] == "day"
    assert daily["ts"].iloc[0] == pd.Timestamp("2024-01-01 09:15", tz=IST).tz_convert("UTC")
    five = source(kite).bars(256265, "5m", dt.date(2024, 1, 1), dt.date(2024, 1, 2))
    assert five["ts"].iloc[0] == pd.Timestamp("2024-01-01 03:45", tz="UTC")
    assert source(kite).bars(1, "1d", dt.date(2024, 1, 6), dt.date(2024, 1, 7)).empty  # weekend


def test_long_ranges_are_chunked_and_throttled() -> None:
    kite, clock = FakeKite(), Clock()
    bars = source(kite, clock).bars(738561, "5m", dt.date(2023, 1, 1), dt.date(2023, 12, 31))
    assert [c[3] for c in kite.calls] == ["5minute"] * 4  # 365 days / 100 per request
    assert kite.calls[0][1] == dt.datetime(2023, 1, 1, 0, 0)
    assert kite.calls[-1][2] == dt.datetime(2023, 12, 31, 23, 59, 59)
    assert bars["ts"].is_unique
    assert sum(clock.slept) == pytest.approx(3 / 3)  # 4 requests, at most 3 per second


def test_transient_errors_are_retried() -> None:
    clock = Clock()
    kite = source(FakeKite(fail_first=2), clock)
    assert len(kite.bars(738561, "1d", dt.date(2024, 1, 1), dt.date(2024, 1, 2))) == 2
    assert 1 in clock.slept and 2 in clock.slept  # backoff


def test_logins_end_at_six_am_ist() -> None:
    assert last_expiry(dt.datetime(2024, 6, 4, 1, 0, tzinfo=IST)) == dt.datetime(
        2024, 6, 3, 6, 0, tzinfo=IST
    )


def test_charges_check_matches_our_profiles() -> None:
    from app.data.kite_charges_check import compare, orders

    sent = orders("SBIN", 1000.0, 100)
    # what Kite would answer if its rates equal ours (worked example in test_charges_profiles)
    totals = [118.7406, 103.7406, 30.3406, 52.3406]  # no depository fee (15.34) on the sell
    notes = [{"charges": {"total": t}} for t in totals]
    rows = compare(notes, sent)
    assert [r[0] for r in rows] == ["CNC BUY", "CNC SELL", "MIS BUY", "MIS SELL"]
    assert all(abs(kite - ours) < 1e-6 for _, kite, ours in rows)
