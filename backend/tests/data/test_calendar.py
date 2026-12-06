import datetime as dt

from app.data.calendar import (
    TradingCalendar,
    nse_calendar,
    session_close_utc,
    session_open_utc,
    trading_date,
)


def test_session_times_in_utc() -> None:
    day = dt.date(2024, 3, 26)
    assert session_open_utc(day) == dt.datetime(2024, 3, 26, 3, 45, tzinfo=dt.UTC)
    assert session_close_utc(day) == dt.datetime(2024, 3, 26, 10, 0, tzinfo=dt.UTC)


def test_trading_date_uses_ist() -> None:
    # 20:00 UTC on the 25th is 01:30 IST on the 26th.
    assert trading_date(dt.datetime(2024, 3, 25, 20, 0, tzinfo=dt.UTC)) == dt.date(2024, 3, 26)


def test_holidays_weekends_and_special_sessions(calendar: TradingCalendar) -> None:
    assert calendar.is_trading_day(dt.date(2024, 3, 26))
    assert not calendar.is_trading_day(dt.date(2024, 3, 25))  # holiday
    assert not calendar.is_trading_day(dt.date(2024, 3, 23))  # Saturday
    assert calendar.is_trading_day(dt.date(2024, 1, 20))  # special Saturday session
    days = calendar.trading_days(dt.date(2024, 3, 21), dt.date(2024, 3, 26))
    assert days == [dt.date(2024, 3, 21), dt.date(2024, 3, 22), dt.date(2024, 3, 26)]


def test_bar_starts(calendar: TradingCalendar) -> None:
    day = dt.date(2024, 3, 26)
    assert len(calendar.bar_starts(day, "1m")) == 375
    assert len(calendar.bar_starts(day, "5m")) == 75
    hourly = calendar.bar_starts(day, "1h")
    assert len(hourly) == 7  # 09:15 .. 15:15, the last one 15 minutes long
    assert hourly[-1] == dt.datetime(2024, 3, 26, 9, 45, tzinfo=dt.UTC)  # 15:15 IST
    assert calendar.bar_starts(day, "1d") == [session_open_utc(day)]


def test_coverage(calendar: TradingCalendar) -> None:
    assert calendar.covers(dt.date(2024, 2, 1), dt.date(2024, 3, 1))
    assert not calendar.covers(dt.date(2023, 12, 1), dt.date(2024, 3, 1))


def test_bundled_nse_calendar_loads() -> None:
    cal = nse_calendar()
    assert cal.coverage is not None and cal.coverage[0] <= dt.date(2016, 1, 1)
    assert not cal.is_trading_day(dt.date(2025, 3, 14))  # Holi
    assert not cal.is_trading_day(dt.date(2025, 8, 15))  # Independence Day
    assert cal.is_trading_day(dt.date(2025, 2, 1))  # Budget-day Saturday session
    assert 10 <= sum(1 for d in cal.holidays if d.year == 2024) <= 25
