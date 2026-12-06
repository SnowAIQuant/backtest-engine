import datetime as dt
from pathlib import Path

import pandas as pd
import pytest

from app.data.calendar import IST
from app.data.ingest import drop_invalid
from app.data.sources.base import FetchRequest
from app.data.sources.csv_source import CsvSource
from app.data.sources.yfinance_source import YFinanceSource, parse_yahoo_symbol
from tests.data.conftest import FIXTURES, daily, ist


def fake_yahoo_history() -> pd.DataFrame:
    """Yahoo-style frame: split-adjusted prices, a 2:1 split on the 3rd day, one dividend."""
    index = pd.DatetimeIndex(
        [pd.Timestamp(d, tz=IST) for d in ("2024-03-20", "2024-03-21", "2024-03-22")]
    )
    return pd.DataFrame(
        {
            "Open": [50.0, 51.0, 104.0],
            "High": [52.0, 53.0, 106.0],
            "Low": [49.0, 50.0, 100.0],
            "Close": [51.0, 52.0, 105.0],
            "Adj Close": [51.0, 52.0, 105.0],
            "Volume": [2000, 4000, 1000],
            "Dividends": [0.0, 2.5, 0.0],
            "Stock Splits": [0.0, 0.0, 2.0],
        },
        index=index,
    )


def test_yfinance_undoes_split_adjustment_without_network() -> None:
    calls = []

    def downloader(symbol: str, interval: str, start: dt.date, end: dt.date | None) -> pd.DataFrame:
        calls.append((symbol, interval))
        return fake_yahoo_history()

    result = YFinanceSource(downloader).fetch(
        FetchRequest("RELIANCE.NS", "1d", dt.date(2024, 3, 1))
    )
    assert calls == [("RELIANCE.NS", "1d")]
    assert result.instrument.key == "NSE:RELIANCE"
    bars = result.bars
    assert bars["close"].tolist() == [102.0, 104.0, 105.0]  # raw: pre-split days x2
    assert bars["volume"].tolist() == [1000.0, 2000.0, 1000.0]
    assert bars["ts"].iloc[0] == ist("2024-03-20 09:15")  # daily bars at session open
    kinds = [(a.kind, a.ex_date) for a in result.actions]
    assert ("split", dt.date(2024, 3, 22)) in kinds
    dividend = next(a for a in result.actions if a.kind == "dividend")
    assert dividend.amount == 5.0  # un-adjusted like the prices


@pytest.mark.parametrize(
    ("symbol", "key", "segment"),
    [
        ("RELIANCE.NS", "NSE:RELIANCE", "EQ"),
        ("M&M.NS", "NSE:M&M", "EQ"),
        ("SBIN.BO", "BSE:SBIN", "EQ"),
        ("^NSEI", "NSE:NIFTY50", "INDEX"),
    ],
)
def test_parse_yahoo_symbol(symbol: str, key: str, segment: str) -> None:
    info = parse_yahoo_symbol(symbol)
    assert (info.key, info.segment) == (key, segment)


def test_parse_yahoo_symbol_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="unsupported Yahoo symbol"):
        parse_yahoo_symbol("AAPL")


def test_yfinance_rejects_unsupported_timeframe() -> None:
    with pytest.raises(ValueError, match="does not provide 3m"):
        YFinanceSource(lambda *a: None).fetch(FetchRequest("SBIN.NS", "3m", dt.date(2024, 1, 1)))


def test_csv_daily_dates_stamped_at_session_open() -> None:
    src = CsvSource(FIXTURES / "sbin_daily.csv")
    result = src.fetch(FetchRequest("sbin", "1d", dt.date(2024, 3, 21), dt.date(2024, 3, 26)))
    assert result.instrument.key == "NSE:SBIN"
    assert list(result.bars["ts"]) == [
        ist("2024-03-21 09:15"),
        ist("2024-03-22 09:15"),
        ist("2024-03-26 09:15"),
    ]
    assert result.bars["close"].tolist() == [758.4, 748.0, 752.1]


def test_csv_intraday_naive_times_read_as_ist() -> None:
    result = CsvSource(FIXTURES / "sbin_5m.csv").fetch(
        FetchRequest("SBIN", "5m", dt.date(2024, 3, 26))
    )
    assert result.bars["ts"].iloc[0] == pd.Timestamp("2024-03-26 03:45", tz="UTC")
    assert len(result.bars) == 4


def test_csv_without_time_column(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    path.write_text("open,high,low,close,volume\n1,2,0.5,1.5,10\n")
    with pytest.raises(ValueError, match="no time column"):
        CsvSource(path).fetch(FetchRequest("X", "1d", dt.date(2024, 1, 1)))


def test_drop_invalid_rows() -> None:
    bars = daily(["2024-03-20", "2024-03-21", "2024-03-22"])
    bars = pd.concat([bars, bars.iloc[[2]]], ignore_index=True)
    bars.loc[0, "low"] = -1
    cleaned, dropped = drop_invalid(bars)
    assert dropped == 2 and len(cleaned) == 2
