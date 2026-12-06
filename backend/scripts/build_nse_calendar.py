"""Regenerate app/data/calendars/nse.csv from Yahoo daily history (needs network).

A weekday is a holiday when fewer than half of the reference series have a bar that day;
a weekend day is a special session when at least half do. Fixed-date national holidays get
their name; others are labelled generically. Review new rows against NSE circulars.

    uv run python scripts/build_nse_calendar.py --start 2015-01-01
"""

import argparse
import datetime as dt
from collections import Counter

import yfinance as yf

from app.data.calendar import NSE_CALENDAR_FILE

REFERENCE = ["^NSEI", "RELIANCE.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS", "TCS.NS"]
FIXED = {
    (1, 26): "Republic Day",
    (5, 1): "Maharashtra Day",
    (8, 15): "Independence Day",
    (10, 2): "Mahatma Gandhi Jayanti",
    (12, 25): "Christmas",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", type=dt.date.fromisoformat, default=dt.date(2015, 1, 1))
    args = parser.parse_args()

    counts: Counter[dt.date] = Counter()
    last_dates: list[dt.date] = []
    for symbol in REFERENCE:
        hist = yf.Ticker(symbol).history(start=args.start.isoformat(), interval="1d")
        dates = {ts.date() for ts in hist.index}
        counts.update(dates)
        last_dates.append(max(dates))
    end = min(last_dates)
    quorum = len(REFERENCE) / 2

    rows: list[tuple[dt.date, str, str]] = []
    day = args.start
    while day <= end:
        traded = counts[day] >= quorum
        if day.weekday() < 5 and not traded:
            rows.append((day, "holiday", FIXED.get((day.month, day.day), "Exchange holiday")))
        elif day.weekday() >= 5 and traded:
            rows.append((day, "special_session", "Weekend trading session"))
        day += dt.timedelta(days=1)

    lines = [
        "# NSE equity trading calendar. Weekdays are trading days unless listed as holiday;",
        "# weekend days are closed unless listed as special_session.",
        f"# Derived from Yahoo daily history of {', '.join(REFERENCE)} by",
        "# scripts/build_nse_calendar.py; verify additions against NSE holiday circulars.",
        f"# coverage: {args.start.isoformat()}..{end.isoformat()}",
        "date,kind,description",
        *(f"{d.isoformat()},{k},{desc}" for d, k, desc in rows),
    ]
    NSE_CALENDAR_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(rows)} rows to {NSE_CALENDAR_FILE} (coverage to {end})")


if __name__ == "__main__":
    main()
