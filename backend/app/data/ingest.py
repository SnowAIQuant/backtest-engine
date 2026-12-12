"""Ingest bars into the database.

Examples (run from backend/):
    python -m app.data.ingest --symbol RELIANCE.NS --timeframe 1d --start 2015-01-01
    python -m app.data.ingest --symbol ^NSEI --timeframe 1d --start 2016-12-01
    python -m app.data.ingest --source csv --file bars.csv --symbol SBIN --exchange NSE \
        --timeframe 5m --start 2024-01-01
    # Zerodha Kite (uv sync --extra kite; log in first: python -m app.data.kite_login)
    python -m app.data.ingest --source kite --symbol RELIANCE TCS "NIFTY 50" \
        --timeframe 1d --start 2010-01-01 --actions-from yahoo
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections.abc import Callable
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.data.calendar import nse_calendar
from app.data.quality import check_bars
from app.data.repository import replace_actions, upsert_bars, upsert_instrument
from app.data.sources.base import DataSource, FetchRequest, FetchResult
from app.data.sources.csv_source import CsvSource
from app.data.sources.yfinance_source import YFinanceSource
from app.data.types import PRICE_COLUMNS, TIMEFRAMES, CorporateAction, InstrumentInfo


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


ActionsLoader = Callable[[InstrumentInfo], list[CorporateAction]]

YAHOO_ACTIONS_FROM = dt.date(1995, 1, 1)


def yahoo_actions(info: InstrumentInfo) -> list[CorporateAction]:
    """Full split/dividend history from Yahoo, for sources without corporate actions."""
    if info.segment != "EQ":
        return []
    suffix = {"NSE": "NS", "BSE": "BO"}[info.exchange]
    request = FetchRequest(f"{info.symbol}.{suffix}", "1d", YAHOO_ACTIONS_FROM)
    return YFinanceSource().fetch(request).actions


def ingest(
    source: DataSource,
    request: FetchRequest,
    session_factory: sessionmaker[Session] = SessionLocal,
    actions_from: tuple[str, ActionsLoader] | None = None,
) -> FetchResult:
    """Fetch, check and store bars. ``actions_from`` = (source name, loader) adds corporate
    actions from another source, stored under that source's name."""
    result = source.fetch(request)
    info = result.instrument
    extra = actions_from[1](info) if actions_from else []
    report = check_bars(
        result.bars,
        instrument=info.key,
        timeframe=request.timeframe,
        calendar=nse_calendar(),
        actions=[*result.actions, *extra],
    )
    print(report.render())
    bars, dropped = drop_invalid(result.bars)
    if dropped:
        print(f"  dropped {dropped} invalid/duplicate row(s) before storing")
    with session_factory.begin() as session:
        instrument = upsert_instrument(session, info)
        written = upsert_bars(session, instrument.id, request.timeframe, bars)
        n_actions = replace_actions(session, instrument.id, result.actions, result.source)
        if actions_from:
            n_actions += replace_actions(session, instrument.id, extra, actions_from[0])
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
    parser.add_argument("--source", choices=["yfinance", "csv", "kite"], default="yfinance")
    parser.add_argument(
        "--symbol",
        required=True,
        nargs="+",
        help='RELIANCE.NS / ^NSEI (yfinance), RELIANCE (csv), RELIANCE / "NIFTY 50" / '
        "BSE:SBIN (kite). Several symbols are ingested one after another.",
    )
    parser.add_argument("--timeframe", required=True, choices=TIMEFRAMES)
    parser.add_argument("--start", required=True, type=dt.date.fromisoformat)
    parser.add_argument("--end", type=dt.date.fromisoformat, default=None)
    parser.add_argument("--file", type=Path, help="CSV file (csv source)")
    parser.add_argument("--exchange", choices=["NSE", "BSE"], default="NSE", help="csv source")
    parser.add_argument("--segment", choices=["EQ", "INDEX"], default="EQ", help="csv source")
    parser.add_argument(
        "--actions-from",
        choices=["yahoo"],
        help="also store splits/dividends from Yahoo (Kite and CSV have none)",
    )
    args = parser.parse_args(argv)

    source: DataSource
    try:
        if args.source == "csv":
            if args.file is None:
                parser.error("--file is required with --source csv")
            if len(args.symbol) > 1:
                parser.error("the csv source takes one --symbol")
            source = CsvSource(args.file, exchange=args.exchange, segment=args.segment)
        elif args.source == "kite":
            from app.data.sources.kite_auth import kite_client
            from app.data.sources.kite_source import KiteSource

            source = KiteSource(
                kite_client(), requests_per_second=get_settings().kite_requests_per_second
            )
        else:
            source = YFinanceSource()
    except (RuntimeError, ImportError) as exc:  # missing credentials / optional dependency
        print(f"error: {exc}", file=sys.stderr)
        return 1
    actions_from = ("yfinance", yahoo_actions) if args.actions_from == "yahoo" else None
    failed = 0
    for symbol in args.symbol:
        try:
            ingest(
                source,
                FetchRequest(symbol, args.timeframe, args.start, args.end),
                actions_from=actions_from,
            )
        except (ValueError, LookupError) as exc:
            print(f"error: {symbol}: {exc}", file=sys.stderr)
            failed += 1
        except Exception as exc:  # e.g. a Kite TokenException: stop, the rest would fail too
            print(f"error: {symbol}: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
    if failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
