"""Ingest bars into the database.

Examples (run from backend/):
    python -m app.data.ingest --symbol RELIANCE.NS --timeframe 1d --start 2015-01-01
    python -m app.data.ingest --symbol ^NSEI --timeframe 1d --start 2016-12-01
    python -m app.data.ingest --source csv --file bars.csv --symbol SBIN --exchange NSE \
        --timeframe 5m --start 2024-01-01
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import SessionLocal
from app.data.calendar import nse_calendar
from app.data.quality import check_bars
from app.data.repository import replace_actions, upsert_bars, upsert_instrument
from app.data.sources.base import DataSource, FetchRequest, FetchResult
from app.data.sources.csv_source import CsvSource
from app.data.sources.yfinance_source import YFinanceSource
from app.data.types import PRICE_COLUMNS, TIMEFRAMES


def drop_invalid(bars: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Remove rows that would violate table constraints, and duplicate timestamps (keep last)."""
    valid = (
        (bars[PRICE_COLUMNS] > 0).all(axis=1)
        & (bars["high"] >= bars["low"])
        & (bars["volume"] >= 0)
        & bars[PRICE_COLUMNS].notna().all(axis=1)
    )
    cleaned = bars[valid].drop_duplicates(subset="ts", keep="last").reset_index(drop=True)
    return cleaned, len(bars) - len(cleaned)


def ingest(
    source: DataSource,
    request: FetchRequest,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> FetchResult:
    result = source.fetch(request)
    info = result.instrument
    report = check_bars(
        result.bars,
        instrument=info.key,
        timeframe=request.timeframe,
        calendar=nse_calendar(),
        actions=result.actions,
    )
    print(report.render())
    bars, dropped = drop_invalid(result.bars)
    if dropped:
        print(f"  dropped {dropped} invalid/duplicate row(s) before storing")
    with session_factory.begin() as session:
        instrument = upsert_instrument(session, info)
        written = upsert_bars(session, instrument.id, request.timeframe, bars)
        n_actions = replace_actions(session, instrument.id, result.actions, result.source)
    print(
        f"stored {written} {request.timeframe} bars and {n_actions} corporate action(s) "
        f"for {info.key}"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.data.ingest",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--source", choices=["yfinance", "csv"], default="yfinance")
    parser.add_argument(
        "--symbol", required=True, help="RELIANCE.NS / ^NSEI (yfinance) or RELIANCE (csv)"
    )
    parser.add_argument("--timeframe", required=True, choices=TIMEFRAMES)
    parser.add_argument("--start", required=True, type=dt.date.fromisoformat)
    parser.add_argument("--end", type=dt.date.fromisoformat, default=None)
    parser.add_argument("--file", type=Path, help="CSV file (csv source)")
    parser.add_argument("--exchange", choices=["NSE", "BSE"], default="NSE", help="csv source")
    parser.add_argument("--segment", choices=["EQ", "INDEX"], default="EQ", help="csv source")
    args = parser.parse_args(argv)

    source: DataSource
    if args.source == "csv":
        if args.file is None:
            parser.error("--file is required with --source csv")
        source = CsvSource(args.file, exchange=args.exchange, segment=args.segment)
    else:
        source = YFinanceSource()
    try:
        ingest(source, FetchRequest(args.symbol, args.timeframe, args.start, args.end))
    except (ValueError, LookupError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
