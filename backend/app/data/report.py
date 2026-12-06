"""Data quality report for stored bars.

python -m app.data.report                      # every instrument and stored timeframe
python -m app.data.report --symbol RELIANCE --timeframe 1d
"""

from __future__ import annotations

import argparse

from sqlalchemy.orm import Session, sessionmaker

from app.core.db import SessionLocal
from app.data.calendar import nse_calendar
from app.data.quality import QualityReport, check_bars
from app.data.repository import (
    get_instrument,
    list_instruments,
    load_actions,
    load_bars,
    stored_timeframes,
)
from app.data.types import TIMEFRAMES


def build_reports(
    exchange: str,
    symbol: str | None,
    timeframe: str | None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[QualityReport]:
    reports: list[QualityReport] = []
    with session_factory() as session:
        instruments = (
            [get_instrument(session, exchange, symbol)] if symbol else list_instruments(session)
        )
        for inst in instruments:
            actions = load_actions(session, inst.id)
            for tf in [timeframe] if timeframe else stored_timeframes(session, inst.id):
                bars = load_bars(session, inst.exchange, inst.symbol, tf)
                reports.append(
                    check_bars(
                        bars,
                        instrument=f"{inst.exchange}:{inst.symbol}",
                        timeframe=tf,
                        calendar=nse_calendar(),
                        actions=actions,
                    )
                )
    return reports


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.data.report",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--symbol", help="e.g. RELIANCE; omit for all instruments")
    parser.add_argument("--exchange", default="NSE", choices=["NSE", "BSE"])
    parser.add_argument("--timeframe", choices=TIMEFRAMES)
    parser.add_argument("--strict", action="store_true", help="exit 1 if any check errors")
    args = parser.parse_args(argv)
    reports = build_reports(args.exchange, args.symbol, args.timeframe)
    if not reports:
        print("no data stored yet")
    for r in reports:
        print(r.render())
    return 1 if args.strict and not all(r.ok for r in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
