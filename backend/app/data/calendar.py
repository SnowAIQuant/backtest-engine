"""NSE trading calendar: session times, holidays, and expected bar timestamps.

All timestamps are stored in UTC; sessions are defined in Asia/Kolkata (IST, no DST).
Holidays come from ``calendars/nse.csv``. Outside the file's coverage range every weekday
is assumed to be a trading day.
"""

from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from app.spec.base import TIMEFRAME_MINUTES

IST = ZoneInfo("Asia/Kolkata")
UTC = dt.UTC
SESSION_OPEN = dt.time(9, 15)
SESSION_CLOSE = dt.time(15, 30)
SESSION_MINUTES = 375

NSE_CALENDAR_FILE = Path(__file__).with_name("calendars") / "nse.csv"


@dataclass(frozen=True)
class TradingCalendar:
    holidays: dict[dt.date, str] = field(default_factory=dict)
    """Weekdays on which the exchange is closed."""
    special_sessions: dict[dt.date, str] = field(default_factory=dict)
    """Weekend days on which the exchange is open (e.g. budget-day Saturdays)."""
    coverage: tuple[dt.date, dt.date] | None = None
    """Date range the holiday list is known to be complete for."""

    def is_trading_day(self, day: dt.date) -> bool:
        if day in self.special_sessions:
            return True
        return day.weekday() < 5 and day not in self.holidays

    def covers(self, start: dt.date, end: dt.date) -> bool:
        return self.coverage is not None and self.coverage[0] <= start and end <= self.coverage[1]

    def trading_days(self, start: dt.date, end: dt.date) -> list[dt.date]:
        """Trading days in [start, end]."""
        days: list[dt.date] = []
        day = start
        while day <= end:
            if self.is_trading_day(day):
                days.append(day)
            day += dt.timedelta(days=1)
        return days

    def bar_starts(self, day: dt.date, timeframe: str) -> list[dt.datetime]:
        """UTC open times of every bar of ``timeframe`` in ``day``'s regular session."""
        if timeframe == "1d":
            return [session_open_utc(day)]
        step = TIMEFRAME_MINUTES[timeframe]
        open_utc = session_open_utc(day)
        return [open_utc + dt.timedelta(minutes=m) for m in range(0, SESSION_MINUTES, step)]


def session_open_utc(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, SESSION_OPEN, tzinfo=IST).astimezone(UTC)


def session_close_utc(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, SESSION_CLOSE, tzinfo=IST).astimezone(UTC)


def trading_date(ts: dt.datetime) -> dt.date:
    """The IST calendar date a UTC timestamp falls on."""
    return ts.astimezone(IST).date()


def load_calendar(path: Path) -> TradingCalendar:
    """Read a calendar CSV: ``date,kind,description`` with kind ``holiday`` or
    ``special_session``, and a ``# coverage: YYYY-MM-DD..YYYY-MM-DD`` comment line."""
    holidays: dict[dt.date, str] = {}
    specials: dict[dt.date, str] = {}
    coverage: tuple[dt.date, dt.date] | None = None
    lines = path.read_text("utf-8").splitlines()
    for line in lines:
        if line.startswith("# coverage:"):
            a, b = line.split(":", 1)[1].strip().split("..")
            coverage = (dt.date.fromisoformat(a), dt.date.fromisoformat(b))
    rows = csv.DictReader(line for line in lines if line and not line.startswith("#"))
    for row in rows:
        day = dt.date.fromisoformat(row["date"])
        if row["kind"] == "holiday":
            holidays[day] = row["description"]
        elif row["kind"] == "special_session":
            specials[day] = row["description"]
        else:
            raise ValueError(f"{path}: unknown kind {row['kind']!r} on {day}")
    return TradingCalendar(holidays, specials, coverage)


@lru_cache
def nse_calendar() -> TradingCalendar:
    return load_calendar(NSE_CALENDAR_FILE)
