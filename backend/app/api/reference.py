"""Reference data for building the UI: the spec schema, indicators, charges profiles and
instruments."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select

from app.api.deps import DB
from app.api.schemas import (
    ChargesProfileOut,
    IndicatorOut,
    InstrumentOut,
    ParamOut,
    TimeframeCoverage,
)
from app.data.models import Instrument, Ohlcv
from app.engine.charges import all_profiles
from app.spec.indicators import INDICATORS
from app.spec.schema import build_schema

router = APIRouter(tags=["reference"])


@router.get("/spec/schema")
def spec_schema() -> dict[str, Any]:
    """JSON Schema of the strategy spec, with the indicator registry as x-indicator-registry."""
    return build_schema()


@router.get("/indicators")
def indicators() -> list[IndicatorOut]:
    return [
        IndicatorOut(
            name=name,
            description=d.description,
            params={
                p: ParamOut(type=pd.kind.__name__, default=pd.default, min=pd.ge, max=pd.le)
                for p, pd in d.params.items()
            },
            outputs=list(d.outputs),
            uses_source=d.uses_source,
            intraday_only=d.intraday_only,
            warmup_bars=d.warmup,
        )
        for name, d in INDICATORS.items()
    ]


@router.get("/charges-profiles")
def charges_profiles() -> list[ChargesProfileOut]:
    """The names a spec's ``backtest.charges_profile`` may use (rates are not exposed)."""
    return [
        ChargesProfileOut(name=p.name, description=p.description, segment=p.segment)
        for p in all_profiles().values()
    ]


@router.get("/instruments")
def instruments(
    db: DB,
    q: str = Query("", max_length=50, description="matches symbol or name, case-insensitive"),
    limit: int = Query(20, ge=1, le=100),
) -> list[InstrumentOut]:
    """Instruments with stored market data, and the timeframes and dates covered."""
    stmt = select(Instrument).order_by(Instrument.symbol).limit(limit)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Instrument.symbol.ilike(like), Instrument.name.ilike(like)))
    rows = list(db.scalars(stmt))
    coverage: dict[int, list[TimeframeCoverage]] = {r.id: [] for r in rows}
    if rows:
        stats = db.execute(
            select(
                Ohlcv.instrument_id,
                Ohlcv.timeframe,
                func.min(Ohlcv.ts),
                func.max(Ohlcv.ts),
                func.count(),
            )
            .where(Ohlcv.instrument_id.in_(coverage))
            .group_by(Ohlcv.instrument_id, Ohlcv.timeframe)
        )
        for inst_id, timeframe, first, last, count in stats:
            coverage[inst_id].append(
                TimeframeCoverage(timeframe=timeframe, first=first, last=last, bars=count)
            )
    return [
        InstrumentOut(
            exchange=r.exchange,
            symbol=r.symbol,
            key=f"{r.exchange}:{r.symbol}",
            name=r.name,
            segment=r.segment,
            tick_size=float(r.tick_size),
            lot_size=r.lot_size,
            data=sorted(coverage[r.id], key=lambda c: c.timeframe),
        )
        for r in rows
    ]
