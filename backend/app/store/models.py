"""Application tables. Schema changes go through Alembic (migrations 0003-0007)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

RUN_STATUSES = ("queued", "running", "succeeded", "failed")


def _now_column() -> Mapped[dt.datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[dt.datetime] = _now_column()


class Strategy(Base):
    __tablename__ = "strategies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))  # copy of the latest spec's metadata.name
    description: Mapped[str] = mapped_column(Text, default="")
    latest_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[dt.datetime] = _now_column()
    updated_at: Mapped[dt.datetime] = _now_column()

    versions: Mapped[list[StrategyVersion]] = relationship(
        back_populates="strategy", cascade="all, delete-orphan", passive_deletes=True
    )


class StrategyVersion(Base):
    """An immutable spec. Saving a strategy always adds a row; rows are never updated."""

    __tablename__ = "strategy_versions"
    __table_args__ = (UniqueConstraint("strategy_id", "version", name="uq_strategy_versions"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    strategy_id: Mapped[int] = mapped_column(
        ForeignKey("strategies.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = _now_column()

    strategy: Mapped[Strategy] = relationship(back_populates="versions")


class BacktestRun(Base):
    __tablename__ = "backtest_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')", name="ck_runs_status"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    strategy_version_id: Mapped[int] = mapped_column(
        ForeignKey("strategy_versions.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(16), default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0.0)  # 0..1
    stage: Mapped[str] = mapped_column(String(32), default="queued")
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[dt.datetime] = _now_column()
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    version: Mapped[StrategyVersion] = relationship()
    result: Mapped[BacktestResultRow | None] = relationship(
        back_populates="run", cascade="all, delete-orphan", passive_deletes=True
    )


class BacktestResultRow(Base):
    """Metrics as JSONB (queryable); trades, equity curve and events as gzip-compressed JSON."""

    __tablename__ = "backtest_results"

    run_id: Mapped[int] = mapped_column(
        ForeignKey("backtest_runs.id", ondelete="CASCADE"), primary_key=True
    )
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB)  # headline numbers for lists
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB)
    trades_gz: Mapped[bytes] = mapped_column(LargeBinary)
    equity_gz: Mapped[bytes] = mapped_column(LargeBinary)
    events_gz: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[dt.datetime] = _now_column()

    run: Mapped[BacktestRun] = relationship(back_populates="result")


AI_STATUSES = ("pending", "ok", "unsupported", "invalid", "refused", "error")


class AiRequest(Base):
    """One natural-language request: the debug log and the per-user rate-limit counter.

    Holds the user's text and what the model returned on each turn. Never credentials.
    """

    __tablename__ = "ai_requests"
    __table_args__ = (
        CheckConstraint(f"status IN {AI_STATUSES}", name="ai_requests_status"),
        Index("ix_ai_requests_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[dt.datetime] = _now_column()
    model: Mapped[str] = mapped_column(String(100))
    prompt: Mapped[str] = mapped_column(Text)
    modifies_spec: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    turns: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)


OPTIMISATION_KINDS = ("grid", "walk_forward")
HOLDOUT_STATES = ("none", "hidden", "running", "revealed", "failed")


class Optimisation(Base):
    """A parameter search over one strategy version: a grid, or a walk-forward analysis.

    ``params`` holds the request (ranges, objective, walk-forward settings, fill mode) and the
    periods it was split into; ``result`` the outcome (best parameters, windows, combined
    out-of-sample equity, warnings). The holdout result is kept apart and only computed when
    the user asks for it.
    """

    __tablename__ = "optimisations"
    __table_args__ = (
        CheckConstraint(f"kind IN {OPTIMISATION_KINDS}", name="optimisations_kind"),
        CheckConstraint(f"status IN {RUN_STATUSES}", name="optimisations_status"),
        CheckConstraint(f"holdout_status IN {HOLDOUT_STATES}", name="optimisations_holdout"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    strategy_version_id: Mapped[int] = mapped_column(
        ForeignKey("strategy_versions.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    stage: Mapped[str] = mapped_column(String(32), default="queued")
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    holdout_status: Mapped[str] = mapped_column(String(16), default="none")
    holdout_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    holdout_revealed_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[dt.datetime] = _now_column()
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    version: Mapped[StrategyVersion] = relationship()
    trials: Mapped[list[OptimisationTrial]] = relationship(
        back_populates="optimisation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="OptimisationTrial.id",
    )


class OptimisationTrial(Base):
    """One parameter combination backtested over one period (``window`` -1 = the whole
    optimisation period of a grid search; otherwise a walk-forward window's in-sample part)."""

    __tablename__ = "optimisation_trials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    optimisation_id: Mapped[int] = mapped_column(
        ForeignKey("optimisations.id", ondelete="CASCADE"), index=True
    )
    window: Mapped[int] = mapped_column(Integer, default=-1)
    values: Mapped[list[Any]] = mapped_column(JSONB)  # one value per range
    start_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    optimisation: Mapped[Optimisation] = relationship(back_populates="trials")


class KiteAccount(Base):
    """A user's own Kite keys and the Zerodha account they logged in to with them.

    ``kite_user`` is set by a successful login, and only then are the account and the API key
    claimed: typing in someone else's key can't block its owner.
    """

    __tablename__ = "kite_accounts"
    __table_args__ = (
        Index(
            "uq_kite_accounts_api_key",
            "api_key",
            unique=True,
            postgresql_where=text("kite_user IS NOT NULL"),
        ),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    api_key: Mapped[str] = mapped_column(String(64))
    api_secret: Mapped[str] = mapped_column(Text)  # encrypted: kite_session.seal
    kite_user: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    created_at: Mapped[dt.datetime] = _now_column()
