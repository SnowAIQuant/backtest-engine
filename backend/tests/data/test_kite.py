"""Kite Connect source, login helper and token handling, against a fake client (no network)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from app.data.adjust import adjust_bars
from app.data.calendar import IST
from app.data.kite_login import request_token_from
from app.data.sources.base import FetchRequest
from app.data.sources.kite_auth import KiteAuthError, last_expiry, load_token, save_token
from app.data.sources.kite_source import KiteSource, chunks, split_symbol, unadjust
from app.data.types import CorporateAction

INSTRUMENTS = [
    {"instrument_token": 738561, "tradingsymbol": "RELIANCE", "name": "RELIANCE INDUSTRIES",
     "exchange": "NSE", "segment": "NSE", "instrument_type": "EQ", "tick_size": 0.1,
     "lot_size": 1},
    {"instrument_token": 256265, "tradingsymbol": "NIFTY 50", "name": "NIFTY 50",
     "exchange": "NSE", "segment": "INDICES", "instrument_type": "EQ", "tick_size": 0.0,
     "lot_size": 0},
    {"instrument_token": 1, "tradingsymbol": "RELIANCE-BL", "name": "x", "exchange": "NSE",
     "segment": "NSE", "instrument_type": "EQ", "tick_size": 0.05, "lot_size": 1},
]  # fmt: skip


class NetworkException(Exception):  # noqa: N818 (named like kiteconnect's transient error)
    pass


class FakeKite:
    def __init__(self, fail_first: int = 0) -> None:
        self.calls: list[tuple[int, dt.datetime, dt.datetime, str]] = []
        self.fail_first = fail_first

    def instruments(self, exchange: str) -> list[dict[str, Any]]:
        return INSTRUMENTS if exchange == "NSE" else []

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
        return [
            {"date": s.to_pydatetime(), "open": 100.0, "high": 101.0, "low": 99.0,
             "close": 100.5, "volume": 1000}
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


def source(
    client: FakeKite,
    clock: Clock | None = None,
    actions: list[CorporateAction] | None = None,
    now: dt.datetime = dt.datetime(2024, 12, 31, 18, 0, tzinfo=IST),
) -> KiteSource:
    c = clock or Clock()
    return KiteSource(
        client,
        requests_per_second=3,
        sleep=c.sleep,
        clock=c,
        actions=lambda info: actions or [],
        now=lambda: now,
    )


def test_chunks_cover_the_range_without_overlap() -> None:
    parts = list(chunks(dt.date(2020, 1, 1), dt.date(2020, 12, 31), 100))
    assert parts[0] == (dt.date(2020, 1, 1), dt.date(2020, 4, 9))
    assert parts[-1][1] == dt.date(2020, 12, 31)
    assert all(b - a <= dt.timedelta(days=99) for a, b in parts)
    assert all(parts[i][1] + dt.timedelta(days=1) == parts[i + 1][0] for i in range(len(parts) - 1))


def test_symbols() -> None:
    assert split_symbol("reliance") == ("NSE", "RELIANCE")
    assert split_symbol("BSE:SBIN") == ("BSE", "SBIN")
    s = source(FakeKite())
    assert s.find("NIFTY50")["instrument_token"] == 256265
    assert s.find("NSE:NIFTY 50")["instrument_token"] == 256265
    with pytest.raises(LookupError):
        s.find("NOPE")


def test_daily_bars_are_stamped_at_the_session_open() -> None:
    kite = FakeKite()
    r = source(kite).fetch(FetchRequest("RELIANCE", "1d", dt.date(2024, 1, 1), dt.date(2024, 1, 5)))
    assert r.instrument.key == "NSE:RELIANCE" and r.instrument.tick_size == 0.1
    assert len(r.bars) == 5 and r.source == "kite" and r.actions == []
    assert r.bars["ts"].iloc[0] == pd.Timestamp("2024-01-01 09:15", tz=IST).tz_convert("UTC")
    assert kite.calls[0][3] == "day"


def test_index_and_intraday() -> None:
    r = source(FakeKite()).fetch(
        FetchRequest("NIFTY 50", "5m", dt.date(2024, 1, 1), dt.date(2024, 1, 2))
    )
    assert r.instrument.key == "NSE:NIFTY50" and r.instrument.segment == "INDEX"
    assert r.bars["ts"].iloc[0] == pd.Timestamp("2024-01-01 03:45", tz="UTC")


def test_long_ranges_are_chunked_and_throttled() -> None:
    kite, clock = FakeKite(), Clock()
    r = source(kite, clock).fetch(
        FetchRequest("RELIANCE", "5m", dt.date(2023, 1, 1), dt.date(2023, 12, 31))
    )
    assert [c[3] for c in kite.calls] == ["5minute"] * 4  # 365 days / 100 per request
    assert kite.calls[0][1] == dt.datetime(2023, 1, 1, 0, 0)
    assert kite.calls[-1][2] == dt.datetime(2023, 12, 31, 23, 59, 59)
    assert r.bars["ts"].is_unique
    # 1 instruments call + 4 history calls, at most 3 per second
    assert sum(clock.slept) == pytest.approx(4 / 3)


def test_transient_errors_are_retried() -> None:
    clock = Clock()
    r = source(FakeKite(fail_first=2), clock).fetch(
        FetchRequest("RELIANCE", "1d", dt.date(2024, 1, 1), dt.date(2024, 1, 2))
    )
    assert len(r.bars) == 2
    assert 1 in clock.slept and 2 in clock.slept  # backoff


def test_token_expires_at_six_am_ist(tmp_path: Path) -> None:
    path = tmp_path / "secrets" / "kite.json"
    obtained = dt.datetime(2024, 6, 3, 8, 0, tzinfo=IST)
    save_token("abc", "AB1234", path, obtained)
    assert json.loads(path.read_text())["user_id"] == "AB1234"
    assert oct(path.stat().st_mode)[-3:] == "600"
    assert load_token(path, dt.datetime(2024, 6, 4, 5, 59, tzinfo=IST)) == "abc"
    with pytest.raises(KiteAuthError, match="expired"):
        load_token(path, dt.datetime(2024, 6, 4, 6, 0, tzinfo=IST))
    with pytest.raises(KiteAuthError, match="kite_login"):
        load_token(tmp_path / "missing.json", obtained)
    assert last_expiry(dt.datetime(2024, 6, 4, 1, 0, tzinfo=IST)) == dt.datetime(
        2024, 6, 3, 6, 0, tzinfo=IST
    )


def test_request_token_from_redirect() -> None:
    url = "http://127.0.0.1/?action=login&type=login&status=success&request_token=XyZ123"
    assert request_token_from(url) == "XyZ123"
    assert request_token_from("  XyZ123\n") == "XyZ123"
    with pytest.raises(ValueError):
        request_token_from("")


def test_charges_check_matches_our_profiles() -> None:
    from app.data.kite_charges_check import compare, orders

    sent = orders("SBIN", 1000.0, 100)
    # what Kite would answer if its rates equal ours (worked example in test_charges_profiles)
    totals = [118.7406, 119.0806, 30.3406, 52.3406]
    notes = [{"charges": {"total": t}} for t in totals]
    rows = compare(notes, sent)
    assert [r[0] for r in rows] == ["CNC BUY", "CNC SELL", "MIS BUY", "MIS SELL"]
    assert all(abs(kite - ours) < 1e-6 for _, kite, ours in rows)


SPLIT = CorporateAction(dt.date(2024, 1, 4), "split", ratio_new=2.0, ratio_old=1.0)


def two_for_one(adjusted: bool) -> pd.DataFrame:
    """1-5 Jan 2024, a 2:1 split on the 4th; the share really traded at 200, then 100."""
    old = 100.0 if adjusted else 200.0
    price = [old, old, old, 101.0, 102.0]
    volume = [2000.0 if adjusted else 1000.0] * 3 + [2000.0] * 2
    ts = [pd.Timestamp(f"2024-01-0{d} 09:15", tz=IST).tz_convert("UTC") for d in range(1, 6)]
    return pd.DataFrame(
        {"ts": ts, "open": price, "high": price, "low": price, "close": price, "volume": volume}
    )


@pytest.mark.parametrize("adjusted", [True, False])
def test_raw_prices_are_recovered_whether_or_not_kite_has_adjusted(adjusted: bool) -> None:
    raw = unadjust(two_for_one(adjusted), [SPLIT])
    assert raw["close"].tolist() == [200, 200, 200, 101, 102]
    assert raw["volume"].tolist() == [1000, 1000, 1000, 2000, 2000]
    # reading them adjusted gives Kite's adjusted series: the split counts once, not twice
    assert adjust_bars(raw, [SPLIT])["close"].tolist() == [100, 100, 100, 101, 102]


def test_nothing_is_stored_without_the_split_history() -> None:
    def down(info: object) -> list[CorporateAction]:
        raise ConnectionError("offline")

    with pytest.raises(ValueError, match="split history"):
        KiteSource(FakeKite(), sleep=lambda s: None, actions=down).fetch(
            FetchRequest("RELIANCE", "1d", dt.date(2024, 1, 1), dt.date(2024, 1, 5))
        )


def test_todays_unfinished_bar_is_left_out() -> None:
    noon = dt.datetime(2024, 1, 5, 12, 0, tzinfo=IST)
    request = FetchRequest("RELIANCE", "1d", dt.date(2024, 1, 1))
    assert len(source(FakeKite(), now=noon).fetch(request).bars) == 4
    evening = noon.replace(hour=16)
    assert len(source(FakeKite(), now=evening).fetch(request).bars) == 5
