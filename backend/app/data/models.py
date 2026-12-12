"""SQLAlchemy table definitions for market data. Schema changes go through Alembic."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Instrument(Base):
    __tablename__ = "instruments"
    __table_args__ = (
        UniqueConstraint("exchange", "symbol", name="uq_instruments_exchange_symbol"),
        CheckConstraint("exchange IN ('NSE', 'BSE')", name="ck_instruments_exchange"),
        CheckConstraint("segment IN ('EQ', 'INDEX')", name="ck_instruments_segment"),
        CheckConstraint("tick_size > 0", name="ck_instruments_tick_size"),
        CheckConstraint("lot_size >= 1", name="ck_instruments_lot_size"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    exchange: Mapped[str] = mapped_column(String(8))
    symbol: Mapped[str] = mapped_column(String(32))
    segment: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(200), default="")
    tick_size: Mapped[float] = mapped_column(Numeric(12, 4, asdecimal=False))
    lot_size: Mapped[int] = mapped_column(Integer, default=1)
    kite_token: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    """Kite's id; null when Kite doesn't list it (delisted, or never synced)."""
    kite_symbol: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Ohlcv(Base):
    """Bars as their source sent them (Kite: adjusted; others: raw, with corporate_actions rows).
    TimescaleDB hypertable partitioned on ``ts``."""

    __tablename__ = "ohlcv"
    __table_args__ = (
        CheckConstraint(
            "open > 0 AND high > 0 AND low > 0 AND close > 0", name="ck_ohlcv_positive"
        ),
        CheckConstraint("high >= low", name="ck_ohlcv_high_low"),
        CheckConstraint("volume >= 0", name="ck_ohlcv_volume"),
        CheckConstraint(
            "timeframe IN ('1m', '3m', '5m', '15m', '30m', '1h', '1d')", name="ck_ohlcv_timeframe"
        ),
    )

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    timeframe: Mapped[str] = mapped_column(String(4), primary_key=True)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(BigInteger)


class CorporateActionRow(Base):
    __tablename__ = "corporate_actions"
    __table_args__ = (
        UniqueConstraint("instrument_id", "ex_date", "kind", name="uq_corporate_actions"),
        CheckConstraint("kind IN ('split', 'bonus', 'dividend')", name="ck_corporate_actions_kind"),
        CheckConstraint(
            "(kind = 'dividend' AND amount IS NOT NULL AND amount >= 0) OR "
            "(kind IN ('split', 'bonus') AND ratio_new > 0 AND ratio_old > 0)",
            name="ck_corporate_actions_values",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"))
    ex_date: Mapped[dt.date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(16))
    ratio_new: Mapped[float | None] = mapped_column(Float, nullable=True)
    ratio_old: Mapped[float | None] = mapped_column(Float, nullable=True)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="")


class PriceCoverage(Base):
    """Days already downloaded from Kite. Bars without a row here came from another source."""

    __tablename__ = "price_coverage"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    timeframe: Mapped[str] = mapped_column(String(4), primary_key=True)
    start_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date] = mapped_column(Date)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
