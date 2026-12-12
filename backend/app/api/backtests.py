"""Backtest runs: enqueue, poll, results, events and price bars for charts."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DB, CurrentUser, EnqueueDep, MarketDep, require_kite
from app.api.schemas import (
    BacktestIn,
    EventsOut,
    PricesOut,
    ResultsOut,
    RunOut,
    Summary,
)
from app.api.strategies import owned, version_row
from app.core.config import get_settings
from app.data.repository import load_bars
from app.engine.compiler import CompileError, compile_strategy
from app.engine.inputs import bars_per_day, load_window
from app.spec import StrategySpec, parse_strategy
from app.store.blobs import unpack
from app.store.models import BacktestRun, StrategyVersion, User
from app.workers.jobs import active_runs, expire_stale_runs

router = APIRouter(prefix="/backtests", tags=["backtests"])

MAX_PRICE_BARS = 200_000


def check_limits(spec: StrategySpec) -> None:
    """Reject runs that are too long or too big before they reach a worker."""
    s = get_settings()
    days = (spec.backtest.end_date - spec.backtest.start_date).days
    intraday = spec.timeframe != "1d"
    max_days = s.max_range_days_intraday if intraday else s.max_range_days_daily
    if days > max_days:
        kind = "intraday" if intraday else "daily"
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"the date range is {days} days; {kind} backtests are limited to {max_days} days",
        )
    try:
        warmup = compile_strategy(spec).warmup_bars
    except CompileError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    start, end = load_window(spec, warmup)
    trading_days = (end - start).days * 5 / 7
    estimate = int(trading_days * bars_per_day(spec.timeframe) * len(spec.universe.instruments))
    if estimate > s.max_bars_per_run:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"about {estimate:,} bars to process exceeds the limit of {s.max_bars_per_run:,}; "
            "shorten the date range or use fewer instruments",
        )


def prices_out(instrument: str, timeframe: str, bars: pd.DataFrame) -> PricesOut:
    return PricesOut(
        instrument=instrument,
        timeframe=timeframe,
        ts=[int(t.value // 1_000_000_000) for t in bars["ts"]],
        open=bars["open"].tolist(),
        high=bars["high"].tolist(),
        low=bars["low"].tolist(),
        close=bars["close"].tolist(),
        volume=[float(v) for v in bars["volume"]],
    )


def run_out(run: BacktestRun) -> RunOut:
    version: StrategyVersion = run.version
    spec = version.spec
    duration = None
    if run.started_at and run.finished_at:
        duration = (run.finished_at - run.started_at).total_seconds()
    summary = Summary(**run.result.summary) if run.result is not None else None
    return RunOut(
        id=run.id,
        strategy_id=version.strategy_id,
        strategy_name=spec["metadata"]["name"],
        version=version.version,
        status=run.status,
        progress=run.progress,
        stage=run.stage,
        params=run.params,
        error=run.error,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        duration_seconds=duration,
        summary=summary,
        instruments=[f"{i['exchange']}:{i['symbol']}" for i in spec["universe"]["instruments"]],
        timeframe=spec["timeframe"],
        start_date=dt.date.fromisoformat(spec["backtest"]["start_date"]),
        end_date=dt.date.fromisoformat(spec["backtest"]["end_date"]),
    )


def owned_run(db: DB, user: User, run_id: int) -> BacktestRun:
    run = db.get(BacktestRun, run_id)
    if run is None or run.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "backtest not found")
    return run


@router.post("", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_kite)])
def create_backtest(body: BacktestIn, db: DB, user: CurrentUser, enqueue: EnqueueDep) -> RunOut:
    """Queue a backtest of a saved strategy version. Poll GET /backtests/{id} for progress."""
    s = get_settings()
    strategy = owned(db, user, body.strategy_id)
    version = version_row(db, strategy, body.version)
    check_limits(parse_strategy(version.spec))
    expire_stale_runs(db, user.id)
    if active_runs(db, user.id) >= s.max_concurrent_jobs_per_user:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"you already have {s.max_concurrent_jobs_per_user} backtests queued or running; "
            "wait for one to finish",
        )
    params: dict[str, Any] = {"fill_mode": body.fill_mode, "benchmark": body.benchmark}
    run = BacktestRun(owner_id=user.id, strategy_version_id=version.id, params=params)
    db.add(run)
    db.commit()
    try:
        run.task_id = enqueue(run.id)
    except Exception as exc:  # broker down
        run.status, run.stage = "failed", "failed"
        run.error = f"could not queue the job: {type(exc).__name__}"
        run.finished_at = dt.datetime.now(dt.UTC)
        db.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, run.error) from exc
    db.commit()
    db.refresh(run)
    return run_out(run)


@router.get("")
def list_backtests(
    db: DB,
    user: CurrentUser,
    strategy_id: int | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[RunOut]:
    expire_stale_runs(db, user.id)
    stmt = (
        select(BacktestRun)
        .where(BacktestRun.owner_id == user.id)
        .options(selectinload(BacktestRun.version), selectinload(BacktestRun.result))
        .order_by(BacktestRun.created_at.desc(), BacktestRun.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if strategy_id is not None:
        stmt = stmt.join(StrategyVersion).where(StrategyVersion.strategy_id == strategy_id)
    return [run_out(r) for r in db.scalars(stmt)]


@router.get("/{run_id}")
def get_backtest(run_id: int, db: DB, user: CurrentUser) -> RunOut:
    """Status and progress (0..1) of a run."""
    expire_stale_runs(db, user.id)
    return run_out(owned_run(db, user, run_id))


def _result(db: DB, user: User, run_id: int) -> BacktestRun:
    run = owned_run(db, user, run_id)
    if run.status != "succeeded" or run.result is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"the backtest has no results (status: {run.status})"
        )
    return run


@router.get("/{run_id}/results")
def get_results(run_id: int, db: DB, user: CurrentUser) -> ResultsOut:
    """Metrics, equity curve (per bar and daily, with the benchmark) and trades."""
    run = _result(db, user, run_id)
    assert run.result is not None
    return ResultsOut.model_validate(
        {
            "run": run_out(run),
            "metrics": run.result.metrics,
            "equity": unpack(run.result.equity_gz),
            "trades": unpack(run.result.trades_gz),
        }
    )


@router.get("/{run_id}/events")
def get_events(
    run_id: int,
    db: DB,
    user: CurrentUser,
    kind: str | None = None,
    instrument: str | None = None,
    limit: int = Query(500, ge=1, le=5000),
    offset: int = Query(0, ge=0),
) -> EventsOut:
    """The engine's event log (signals, fills, exits, skips, cancels)."""
    run = _result(db, user, run_id)
    assert run.result is not None
    events: list[dict[str, Any]] = unpack(run.result.events_gz)
    if kind:
        events = [e for e in events if e["kind"] == kind]
    if instrument:
        events = [e for e in events if e["instrument"] == instrument]
    return EventsOut.model_validate(
        {"total": len(events), "events": events[offset : offset + limit]}
    )


@router.get("/{run_id}/prices")
def get_prices(
    run_id: int, instrument: str, db: DB, user: CurrentUser, market: MarketDep
) -> PricesOut:
    """Adjusted OHLCV of one of the run's instruments over the run's period (for charts)."""
    run = owned_run(db, user, run_id)
    spec = run.version.spec
    keys = {f"{i['exchange']}:{i['symbol']}" for i in spec["universe"]["instruments"]}
    if instrument not in keys:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{instrument} is not in this backtest")
    parsed = parse_strategy(spec)
    exchange, symbol = instrument.split(":", 1)
    market.ensure(
        exchange,
        symbol,
        parsed.timeframe,
        parsed.backtest.start_date,
        parsed.backtest.end_date,
    )
    start, end = load_window(parsed, 0)
    start = max(start, dt.datetime.combine(parsed.backtest.start_date, dt.time(), dt.UTC))
    bars = load_bars(
        db,
        exchange,
        symbol,
        parsed.timeframe,
        start=start - dt.timedelta(hours=6),
        end=end,
        adjusted=True,
    )
    if len(bars) > MAX_PRICE_BARS:
        bars = bars.iloc[-MAX_PRICE_BARS:]
    return prices_out(instrument, parsed.timeframe, bars)
