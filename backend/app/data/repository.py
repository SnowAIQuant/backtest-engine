"""Database access for instruments, bars and corporate actions."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.data.adjust import adjust_bars
from app.data.models import CorporateActionRow, Instrument, Ohlcv
from app.data.resample import can_resample, resample_bars
from app.data.types import BAR_COLUMNS, TIMEFRAMES, CorporateAction, InstrumentInfo, empty_bars

_BATCH = 5000


def upsert_instrument(session: Session, info: InstrumentInfo) -> Instrument:
    stmt = (
        insert(Instrument)
        .values(
            exchange=info.exchange,
            symbol=info.symbol,
            segment=info.segment,
            name=info.name,
            tick_size=info.tick_size,
            lot_size=info.lot_size,
        )
        .on_conflict_do_update(
            constraint="uq_instruments_exchange_symbol",
            set_={"segment": info.segment, "lot_size": info.lot_size, "tick_size": info.tick_size},
        )
        .returning(Instrument.id)
    )
    instrument_id = session.execute(stmt).scalar_one()
    if info.name:
        session.get_one(Instrument, instrument_id).name = info.name
    return session.get_one(Instrument, instrument_id)


def get_instrument(session: Session, exchange: str, symbol: str) -> Instrument:
    found = session.scalars(
        select(Instrument).where(Instrument.exchange == exchange, Instrument.symbol == symbol)
    ).one_or_none()
    if found is None:
        raise LookupError(f"unknown instrument {exchange}:{symbol}; ingest it first")
    return found


def list_instruments(session: Session) -> list[Instrument]:
    return list(
        session.scalars(select(Instrument).order_by(Instrument.exchange, Instrument.symbol))
    )


def upsert_bars(session: Session, instrument_id: int, timeframe: str, bars: pd.DataFrame) -> int:
    """Insert or replace raw bars. Returns the number of rows written."""
    ts = [t.to_pydatetime() for t in pd.DatetimeIndex(bars["ts"])]
    cols = {c: bars[c].to_numpy(dtype="float64") for c in ("open", "high", "low", "close")}
    volume = bars["volume"].to_numpy(dtype="float64").round().astype("int64")
    records = [
        {
            "instrument_id": instrument_id,
            "timeframe": timeframe,
            "ts": ts[i],
            "open": float(cols["open"][i]),
            "high": float(cols["high"][i]),
            "low": float(cols["low"][i]),
            "close": float(cols["close"][i]),
            "volume": int(volume[i]),
        }
        for i in range(len(bars))
    ]
    for i in range(0, len(records), _BATCH):
        stmt = insert(Ohlcv).values(records[i : i + _BATCH])
        stmt = stmt.on_conflict_do_update(
            index_elements=["instrument_id", "timeframe", "ts"],
            set_={c: stmt.excluded[c] for c in ("open", "high", "low", "close", "volume")},
        )
        session.execute(stmt)
    return len(records)


def replace_actions(
    session: Session, instrument_id: int, actions: Iterable[CorporateAction], source: str
) -> int:
    """Replace this source's corporate actions for an instrument."""
    session.execute(
        delete(CorporateActionRow).where(
            CorporateActionRow.instrument_id == instrument_id, CorporateActionRow.source == source
        )
    )
    rows = [
        CorporateActionRow(
            instrument_id=instrument_id,
            ex_date=a.ex_date,
            kind=a.kind,
            ratio_new=a.ratio_new,
            ratio_old=a.ratio_old,
            amount=a.amount,
            source=source,
        )
        for a in actions
    ]
    session.add_all(rows)
    return len(rows)


def load_actions(session: Session, instrument_id: int) -> list[CorporateAction]:
    rows = session.scalars(
        select(CorporateActionRow)
        .where(CorporateActionRow.instrument_id == instrument_id)
        .order_by(CorporateActionRow.ex_date)
    )
    return [
        CorporateAction(r.ex_date, r.kind, r.ratio_new, r.ratio_old, r.amount)  # type: ignore[arg-type]
        for r in rows
    ]


def stored_timeframes(session: Session, instrument_id: int) -> list[str]:
    found = set(
        session.scalars(
            select(Ohlcv.timeframe).where(Ohlcv.instrument_id == instrument_id).distinct()
        )
    )
    return [tf for tf in TIMEFRAMES if tf in found]


def _load_raw(
    session: Session,
    instrument_id: int,
    timeframe: str,
    start: dt.datetime | None,
    end: dt.datetime | None,
) -> pd.DataFrame:
    stmt = select(Ohlcv.ts, Ohlcv.open, Ohlcv.high, Ohlcv.low, Ohlcv.close, Ohlcv.volume).where(
        Ohlcv.instrument_id == instrument_id, Ohlcv.timeframe == timeframe
    )
    if start is not None:
        stmt = stmt.where(Ohlcv.ts >= start)
    if end is not None:
        stmt = stmt.where(Ohlcv.ts < end)
    rows = session.execute(stmt.order_by(Ohlcv.ts)).all()
    if not rows:
        return empty_bars()
    df = pd.DataFrame(rows, columns=BAR_COLUMNS)
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    df["volume"] = df["volume"].astype("float64")
    return df


def load_bars(
    session: Session,
    exchange: str,
    symbol: str,
    timeframe: str,
    *,
    start: dt.datetime | None = None,
    end: dt.datetime | None = None,
    adjusted: bool = False,
) -> pd.DataFrame:
    """Bars in [start, end). If ``timeframe`` is not stored it is built from the closest
    stored lower timeframe. ``adjusted=True`` applies split/bonus adjustment."""
    instrument = get_instrument(session, exchange, symbol)
    stored = stored_timeframes(session, instrument.id)
    if timeframe in stored:
        bars = _load_raw(session, instrument.id, timeframe, start, end)
    else:
        sources = [tf for tf in reversed(stored) if can_resample(tf, timeframe)]
        if not sources:
            raise LookupError(
                f"no {timeframe} bars for {exchange}:{symbol} and none that can be resampled "
                f"(stored: {stored or 'none'})"
            )
        lower = _load_raw(session, instrument.id, sources[0], start, end)
        bars = resample_bars(lower, sources[0], timeframe)
    if adjusted:
        bars = adjust_bars(bars, load_actions(session, instrument.id))
    return bars
