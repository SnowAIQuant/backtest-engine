"""Loading a spec's bars (and a benchmark) from the database, for the CLI and the workers."""

from __future__ import annotations

import datetime as dt
from typing import cast

import pandas as pd
from sqlalchemy.orm import Session

from app.data.calendar import IST
from app.data.repository import get_instrument, load_bars
from app.data.types import InstrumentInfo, Segment
from app.spec import StrategySpec
from app.spec.base import TIMEFRAME_MINUTES, is_intraday


def instrument_key(exchange: str, symbol: str) -> str:
    return f"{exchange}:{symbol}"


def bars_per_day(timeframe: str) -> int:
    return 375 // TIMEFRAME_MINUTES[timeframe] + 1 if is_intraday(timeframe) else 1


def load_window(spec: StrategySpec, warmup_bars: int) -> tuple[dt.datetime, dt.datetime]:
    """UTC [start, end) to load: early enough before start_date to warm indicators up
    (calendar days = 2 x trading days needed, plus slack), through end_date."""
    per_day = bars_per_day(spec.timeframe)
    days_back = (warmup_bars // per_day + 1) * 2 + 10
    start = pd.Timestamp(spec.backtest.start_date - dt.timedelta(days=days_back), tz=IST)
    end = pd.Timestamp(spec.backtest.end_date + dt.timedelta(days=1), tz=IST)
    return start.to_pydatetime(), end.to_pydatetime()


def load_inputs(
    session: Session, spec: StrategySpec, warmup_bars: int
) -> tuple[dict[str, pd.DataFrame], dict[str, InstrumentInfo]]:
    """Adjusted bars per instrument (keyed EXCHANGE:SYMBOL) and their instrument info.
    Raises LookupError for an instrument that isn't in the database."""
    start, end = load_window(spec, warmup_bars)
    data: dict[str, pd.DataFrame] = {}
    infos: dict[str, InstrumentInfo] = {}
    for inst in spec.universe.instruments:
        row = get_instrument(session, inst.exchange, inst.symbol)
        key = instrument_key(inst.exchange, inst.symbol)
        infos[key] = InstrumentInfo(
            inst.exchange,
            inst.symbol,
            cast(Segment, row.segment),
            row.name,
            float(row.tick_size),
            row.lot_size,
        )
        data[key] = load_bars(
            session, inst.exchange, inst.symbol, spec.timeframe, start=start, end=end, adjusted=True
        )
    return data, infos


def load_benchmark(session: Session, spec: StrategySpec, key: str) -> pd.DataFrame:
    """Adjusted daily bars of ``key`` (EXCHANGE:SYMBOL) from shortly before the start date."""
    exchange, symbol = key.split(":", 1)
    start = pd.Timestamp(spec.backtest.start_date - dt.timedelta(days=15), tz=IST)
    end = pd.Timestamp(spec.backtest.end_date + dt.timedelta(days=1), tz=IST)
    return load_bars(
        session,
        exchange,
        symbol,
        "1d",
        start=start.to_pydatetime(),
        end=end.to_pydatetime(),
        adjusted=True,
    )
