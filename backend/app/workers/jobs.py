"""Executing one backtest run: load data, run the engine, compute metrics, store results.

The run row is the source of truth for status and progress. Progress is written at most
every ``PROGRESS_INTERVAL`` seconds. A run past ``job_timeout_seconds`` is aborted from the
engine's progress callback (works in any worker pool); Celery's time limits are a backstop.
"""

from __future__ import annotations

import datetime as dt
import logging
import time
from collections.abc import Callable

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.db import session_factory
from app.data.market import DAILY_FROM, MarketDataError
from app.engine.backtest import run_backtest
from app.engine.compiler import CompileError, compile_strategy
from app.engine.inputs import load_benchmark, load_inputs
from app.metrics import compute_metrics
from app.spec import parse_strategy
from app.store.blobs import pack
from app.store.models import BacktestResultRow, BacktestRun
from app.store.results import (
    equity_payload,
    events_payload,
    metrics_payload,
    summary_payload,
    trades_payload,
)
from app.workers.market_data import ensure_inputs, market_for

log = logging.getLogger(__name__)

PROGRESS_INTERVAL = 0.5  # seconds between progress writes
ACTIVE = ("queued", "running")


class JobError(Exception):
    """A failure with a message meant for the user."""


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _set(session: Session, run: BacktestRun, **values: object) -> None:
    for key, value in values.items():
        setattr(run, key, value)
    session.commit()


def execute_run(run_id: int, factory: sessionmaker[Session] | None = None) -> str:
    """Run backtest ``run_id`` to completion; returns the final status."""
    settings = get_settings()
    factory = factory or session_factory()
    with factory() as session:
        run = session.get(BacktestRun, run_id)
        if run is None:
            log.warning("backtest run %s no longer exists", run_id)
            return "missing"
        if run.status != "queued":
            return run.status
        started = time.monotonic()
        deadline = started + settings.job_timeout_seconds
        _set(
            session, run, status="running", stage="getting prices", progress=0.02, started_at=_now()
        )
        try:
            _execute(session, run, deadline)
        except JobError as exc:
            session.rollback()
            _set(session, run, status="failed", stage="failed", error=str(exc), finished_at=_now())
        except Exception as exc:  # report, never leave a run stuck in "running"
            log.exception("backtest run %s crashed", run_id)
            session.rollback()
            name = type(exc).__name__
            if name == "SoftTimeLimitExceeded":
                message = f"timed out after {settings.job_timeout_seconds} s"
            else:
                message = f"internal error ({name}): {exc}"
            _set(session, run, status="failed", stage="failed", error=message, finished_at=_now())
        return run.status


def _execute(session: Session, run: BacktestRun, deadline: float) -> None:
    settings = get_settings()
    spec = parse_strategy(run.version.spec)
    try:
        warmup = compile_strategy(spec).warmup_bars
    except CompileError as exc:
        raise JobError(str(exc)) from exc
    market = market_for(run.owner_id)
    try:
        ensure_inputs(market, spec, warmup)
        data, infos = load_inputs(session, spec, warmup)
    except (LookupError, MarketDataError) as exc:
        raise JobError(str(exc)) from exc
    total = sum(len(frame) for frame in data.values())
    if total == 0:
        raise JobError("no bars in the requested period")
    if total > settings.max_bars_per_run:
        raise JobError(
            f"{total:,} bars to process exceeds the limit of {settings.max_bars_per_run:,}; "
            "shorten the date range or use fewer instruments"
        )
    _set(session, run, stage="running", progress=0.1)

    last_write = time.monotonic()

    def on_progress(fraction: float) -> None:
        nonlocal last_write
        now = time.monotonic()
        if now > deadline:
            raise JobError(f"timed out after {settings.job_timeout_seconds} s")
        if now - last_write >= PROGRESS_INTERVAL:
            _set(session, run, progress=round(0.1 + 0.8 * fraction, 3))
            last_write = now

    params = run.params or {}
    fill_mode = params.get("fill_mode", "next_open")
    try:
        result = run_backtest(spec, data, infos, fill_mode=fill_mode, on_progress=on_progress)
    except ValueError as exc:  # e.g. an unknown charges profile
        raise JobError(str(exc)) from exc
    _set(session, run, stage="computing metrics", progress=0.92)

    bench_key = params.get("benchmark")
    bench_bars = None
    bench_note = None
    if bench_key:
        try:
            exchange, symbol = bench_key.split(":", 1)
            market.ensure(exchange, symbol, "1d", DAILY_FROM, spec.backtest.end_date)
            bench_bars = load_benchmark(session, spec, bench_key)
            if bench_bars.empty:
                bench_bars, bench_note = None, f"no {bench_key} bars in the period"
        except (LookupError, MarketDataError) as exc:
            bench_note = str(exc)
    try:
        metrics = compute_metrics(result, bench_bars, benchmark_name=bench_key or "")
    except ValueError as exc:  # benchmark does not cover the period
        bench_bars, bench_note = None, str(exc)
        metrics = compute_metrics(result)
    if bench_note:
        result.warnings.append(f"benchmark skipped: {bench_note}")

    session.add(
        BacktestResultRow(
            run_id=run.id,
            summary=summary_payload(metrics),
            metrics=metrics_payload(result, metrics),
            trades_gz=pack(trades_payload(result)),
            equity_gz=pack(equity_payload(result, metrics, bench_bars)),
            events_gz=pack(events_payload(result)),
        )
    )
    _set(session, run, status="succeeded", stage="done", progress=1.0, finished_at=_now())


def expire_stale_runs(session: Session, owner_id: int | None = None) -> int:
    """Fail runs whose worker evidently died: running longer than the timeout (+1 min), or
    queued for over an hour. Returns how many were changed."""
    s = get_settings()
    now = _now()
    stmt = (
        update(BacktestRun)
        .where(
            or_(
                (BacktestRun.status == "running")
                & (BacktestRun.started_at < now - dt.timedelta(seconds=s.job_timeout_seconds + 60)),
                (BacktestRun.status == "queued")
                & (BacktestRun.created_at < now - dt.timedelta(hours=1)),
            )
        )
        .values(
            status="failed",
            stage="failed",
            error="the job was lost (worker stopped or timed out)",
            finished_at=now,
        )
    )
    if owner_id is not None:
        stmt = stmt.where(BacktestRun.owner_id == owner_id)
    changed = session.execute(stmt).rowcount  # type: ignore[attr-defined]
    session.commit()
    return int(changed or 0)


def active_runs(session: Session, owner_id: int) -> int:
    return len(
        session.scalars(
            select(BacktestRun.id).where(
                BacktestRun.owner_id == owner_id, BacktestRun.status.in_(ACTIVE)
            )
        ).all()
    )


Enqueue = Callable[[int], str | None]
