import datetime as dt

import pandas as pd

from app.data.calendar import TradingCalendar
from app.data.quality import check_bars
from app.data.types import CorporateAction
from tests.data.conftest import daily, flat_bars, ist

DAYS = ["2024-03-20", "2024-03-21", "2024-03-22", "2024-03-26", "2024-03-27"]


def run(bars: pd.DataFrame, calendar: TradingCalendar, timeframe: str = "1d", **kw: object):  # type: ignore[no-untyped-def]
    return check_bars(bars, instrument="NSE:TEST", timeframe=timeframe, calendar=calendar, **kw)  # type: ignore[arg-type]


def test_clean_daily_data_has_no_issues(calendar: TradingCalendar) -> None:
    report = run(daily(DAYS), calendar)
    assert report.ok and report.issues == []
    assert "OK: no issues found" in report.render()


def test_detects_each_problem(calendar: TradingCalendar) -> None:
    bars = daily(DAYS)
    bars = pd.concat([bars, bars.iloc[[1]]]).sort_values("ts", kind="stable").reset_index(drop=True)
    bars.loc[0, "low"] = 0  # zero price
    bars.loc[3, ["high", "low"]] = [90, 95]  # high < low
    bars.loc[4, "close"] = 150  # close above high
    bars.loc[5, "volume"] = -5
    report = run(bars, calendar)
    counts = report.counts()
    assert counts["duplicate"] == 1
    assert counts["non_positive_price"] == 1
    assert counts["high_below_low"] == 1
    assert counts["ohlc_inconsistent"] >= 1
    assert counts["negative_volume"] == 1
    assert not report.ok


def test_gap_is_reported_as_a_run(calendar: TradingCalendar) -> None:
    report = run(daily(["2024-03-20", "2024-03-27"]), calendar)
    gaps = [i for i in report.issues if i.check == "gap"]
    # 21st, 22nd and 26th are missing; the 25th is a holiday so the run is contiguous.
    assert [g.detail for g in gaps] == ["missing 2024-03-21 .. 2024-03-26"]
    assert report.ok  # gaps are warnings


def test_bar_on_holiday_and_off_grid(calendar: TradingCalendar) -> None:
    bars = daily(["2024-03-22", "2024-03-25", "2024-03-26"])
    bars.loc[2, "ts"] = ist("2024-03-26 10:00")
    report = run(bars, calendar)
    counts = report.counts()
    assert counts["non_trading_day"] == 1
    assert counts["off_session_grid"] == 1


def test_intraday_gaps_and_session(calendar: TradingCalendar) -> None:
    bars = flat_bars("2024-03-26 09:15", 75, 5)
    bars = bars.drop(index=[10, 11, 12]).reset_index(drop=True)
    report = run(bars, calendar, timeframe="5m")
    assert [i.detail for i in report.issues if i.check == "gap"] == [
        "missing 2024-03-26 10:05 .. 2024-03-26 10:15"
    ]


def test_large_move_flagged_unless_explained(calendar: TradingCalendar) -> None:
    bars = daily(["2024-03-21", "2024-03-22"])
    bars.loc[1, ["open", "high", "low", "close"]] = [50, 52, 48, 50.5]
    assert run(bars, calendar).counts()["large_move"] == 1
    bonus = CorporateAction(dt.date(2024, 3, 22), "bonus", ratio_new=1, ratio_old=1)
    assert run(bars, calendar, actions=[bonus]).counts()["large_move"] == 0


def test_note_when_calendar_does_not_cover_range(calendar: TradingCalendar) -> None:
    report = run(daily(["2023-12-28", "2023-12-29"]), calendar)
    assert any("does not fully cover" in n for n in report.notes)
