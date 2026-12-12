"""Browse every stock and index on Kite, and see its price history and latest price."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import ColumnElement, case, func, or_, select

from app.api.backtests import prices_out
from app.api.deps import DB, MarketDep, require_kite
from app.api.schemas import InstrumentOut, InstrumentPage, PricesOut, QuoteOut
from app.data.calendar import IST
from app.data.market import DAILY_FROM
from app.data.models import Instrument
from app.data.repository import get_instrument, load_bars
from app.spec.base import Timeframe

router = APIRouter(tags=["market"], dependencies=[Depends(require_kite)])

# How far back a chart goes (days). Daily charts show everything.
CHART_DAYS = {"1m": 7, "3m": 20, "5m": 60, "15m": 180, "30m": 365, "1h": 730}


@router.get("/instruments")
def instruments(
    db: DB,
    market: MarketDep,
    q: str = Query("", max_length=50, description="matches symbol or name, case-insensitive"),
    segment: Literal["EQ", "INDEX"] | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> InstrumentPage:
    """Stocks, ETFs and indices on Kite. Symbols that start with ``q`` come first."""
    market.sync_catalog()
    where: list[ColumnElement[bool]] = [Instrument.kite_token.is_not(None)]
    if segment:
        where.append(Instrument.segment == segment)
    order = [Instrument.symbol]
    term = q.strip()
    if term:
        safe = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        squeezed = safe.replace(" ", "")  # "nifty 50" finds NIFTY50
        where.append(
            or_(
                Instrument.symbol.ilike(f"%{squeezed}%"),
                Instrument.name.ilike(f"%{safe}%"),
            )
        )
        rank = case(
            (func.upper(Instrument.symbol) == term.replace(" ", "").upper(), 0),
            (Instrument.symbol.ilike(f"{squeezed}%"), 1),
            (Instrument.name.ilike(f"{safe}%"), 2),
            else_=3,
        )
        order = [rank, Instrument.symbol]  # type: ignore[list-item]
    total = db.scalar(select(func.count()).select_from(Instrument).where(*where)) or 0
    rows = db.scalars(select(Instrument).where(*where).order_by(*order).limit(limit).offset(offset))
    return InstrumentPage(total=total, items=[instrument_out(r) for r in rows])


def instrument_out(r: Instrument) -> InstrumentOut:
    return InstrumentOut(
        exchange=r.exchange,
        symbol=r.symbol,
        key=f"{r.exchange}:{r.symbol}",
        name=r.name,
        segment=r.segment,
    )


def chosen(db: DB, instrument: str) -> Instrument:
    """The ``instrument=EXCHANGE:SYMBOL`` query parameter."""
    exchange, _, symbol = instrument.partition(":")
    try:
        return get_instrument(db, exchange, symbol)
    except LookupError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"{instrument} isn't on Kite's list"
        ) from exc


Chosen = Annotated[Instrument, Depends(chosen)]


@router.get("/market/instrument")
def instrument(inst: Chosen) -> InstrumentOut:
    return instrument_out(inst)


@router.get("/market/quote")
def quote(inst: Chosen, market: MarketDep) -> QuoteOut:
    """The latest price, straight from Kite."""
    return QuoteOut.model_validate(market.quote(inst))


@router.get("/market/prices")
def prices(inst: Chosen, db: DB, market: MarketDep, timeframe: Timeframe = "1d") -> PricesOut:
    """Price history up to now; days not stored yet are downloaded first."""
    today = dt.datetime.now(IST).date()
    days = CHART_DAYS.get(timeframe)
    start = today - dt.timedelta(days=days) if days else DAILY_FROM
    market.ensure(inst.exchange, inst.symbol, timeframe, start)
    try:
        bars = load_bars(
            db,
            inst.exchange,
            inst.symbol,
            timeframe,
            start=dt.datetime.combine(start, dt.time(), IST),
            adjusted=True,
        )
    except LookupError:  # Kite has no bars at all for it
        bars = pd.DataFrame()
    live = market.today(inst, timeframe)
    frames = [f for f in (bars, live) if len(f)]
    if not frames:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"Kite has no {timeframe} prices for {inst.symbol}"
        )
    merged = pd.concat(frames).drop_duplicates("ts", keep="last")
    return prices_out(f"{inst.exchange}:{inst.symbol}", timeframe, merged)
