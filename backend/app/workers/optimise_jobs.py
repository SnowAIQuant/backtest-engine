"""Optimisation jobs: one task per trial (run in parallel), then ``finalize``; the holdout is
only backtested by ``reveal_holdout``, when the user asks.

Each trial loads bars only up to its own period's end (``load_inputs`` reads through the spec's
end_date, which ``evaluate`` sets to the period), and ``evaluate`` cuts them again. In-sample
trials therefore never see their window's out-of-sample bars, and nothing before
``reveal_holdout`` sees the holdout.
"""

from __future__ import annotations

import datetime as dt
import logging
import statistics
from collections.abc import Callable
from typing import Any

import pandas as pd
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.db import session_factory
from app.data.market import MarketDataError
from app.engine.inputs import load_inputs
from app.metrics.drawdown import drawdown_stats
from app.metrics.returns import cagr, sharpe, simple_returns, total_return
from app.optimise.evaluate import Loader, TrialMetrics, evaluate
from app.optimise.robustness import (
    Point,
    best_point,
    grid_warnings,
    is_isolated_peak,
    walk_forward_warnings,
)
from app.optimise.space import ParamRange, assign, grid_index
from app.optimise.windows import Period
from app.spec import StrategySpec
from app.store.models import Optimisation, OptimisationTrial
from app.workers.market_data import ensure_inputs, market_for

log = logging.getLogger(__name__)

ACTIVE = ("queued", "running")
OBJECTIVE_LABELS = {
    "sharpe": "Sharpe ratio",
    "cagr": "CAGR",
    "total_return": "total return",
    "calmar": "Calmar ratio",
}

LoaderFactory = Callable[[Session, int], Loader]
OptimiseEnqueue = Callable[[int, list[int]], str | None]
HoldoutEnqueue = Callable[[int], str | None]


def db_loader(session: Session, owner_id: int) -> Loader:
    """Bars from the database, downloading what's missing first. The download may store later
    days too, but ``load_inputs`` still reads only up to the spec's end date."""
    market = market_for(owner_id)

    def load(spec: StrategySpec, warmup: int) -> Any:
        ensure_inputs(market, spec, warmup)
        return load_inputs(session, spec, warmup)

    return load


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _ranges(opt: Optimisation) -> list[ParamRange]:
    return [ParamRange.model_validate(r) for r in opt.params["ranges"]]


def _period(d: dict[str, str]) -> Period:
    return Period(dt.date.fromisoformat(d["start"]), dt.date.fromisoformat(d["end"]))


def _values(raw: list[Any]) -> tuple[Any, ...]:
    return tuple(raw)


# ------------------------------------------------------------------ trials


def run_trial(
    trial_id: int,
    factory: sessionmaker[Session] | None = None,
    loader: LoaderFactory = db_loader,
) -> str:
    """Backtest one trial; never raises (a failed trial is recorded and skipped)."""
    factory = factory or session_factory()
    with factory() as session:
        trial = session.get(OptimisationTrial, trial_id)
        if trial is None:
            return "missing"
        opt = trial.optimisation
        if opt.status == "queued":
            opt.status, opt.stage, opt.started_at = "running", "running trials", _now()
            session.commit()
        trial.status = "running"
        session.commit()
        try:
            spec = assign(opt.version.spec, _ranges(opt), _values(trial.values))
            metrics, _ = evaluate(
                spec,
                Period(trial.start_date, trial.end_date),
                loader(session, opt.owner_id),
                objective=opt.params["objective"],
                fill_mode=opt.params.get("fill_mode", "next_open"),
            )
            trial.metrics, trial.status = metrics.as_dict(), "succeeded"
        except Exception as exc:  # keep going; the trial is reported as failed
            session.rollback()
            log.info("trial %s failed: %s", trial_id, exc)
            trial = session.get(OptimisationTrial, trial_id)
            assert trial is not None
            known = isinstance(exc, MarketDataError)
            trial.error = str(exc) if known else f"{type(exc).__name__}: {exc}"
            trial.status = "failed"
        session.commit()
        return trial.status


# ------------------------------------------------------------------ finalize


def _points(trials: list[OptimisationTrial], ranges: list[ParamRange]) -> list[Point]:
    return [
        Point(
            grid_index(ranges, _values(t.values)),
            (t.metrics or {}).get("objective"),
            int((t.metrics or {}).get("trades", 0)),
        )
        for t in trials
        if t.status == "succeeded" and t.metrics is not None
    ]


def _by_index(
    trials: list[OptimisationTrial], ranges: list[ParamRange]
) -> dict[tuple[int, ...], OptimisationTrial]:
    return {grid_index(ranges, _values(t.values)): t for t in trials}


def combine_equity(curves: list[pd.Series], initial: float) -> pd.Series:
    """Chain out-of-sample equity curves: each window's daily returns, compounded from
    ``initial`` (each window starts flat with fresh capital, so only returns carry over)."""
    usable = [c for c in curves if len(c) > 1]
    if not usable:
        return pd.Series([initial], dtype=float)
    returns = pd.concat([simple_returns(c) for c in usable])
    returns = returns[~returns.index.duplicated(keep="last")].sort_index()
    equity = initial * (1 + returns).cumprod()
    first = pd.Series([initial], index=[usable[0].index[0]])
    combined: pd.Series = pd.concat([first, equity])
    return combined


def _curve(equity: pd.Series) -> list[list[Any]]:
    return [[str(d), round(float(v), 2)] for d, v in equity.items()]


def _series_stats(equity: pd.Series, trades: int) -> dict[str, Any]:
    s = get_settings()
    rets = simple_returns(equity) if len(equity) > 1 else pd.Series(dtype=float)
    return {
        "total_return": total_return(equity),
        "cagr": cagr(equity),
        "sharpe": sharpe(rets, s.risk_free_rate, s.trading_days_per_year),
        "max_drawdown": drawdown_stats(equity).max_drawdown_pct,
        "trades": trades,
    }


def finalize(
    optimisation_id: int,
    factory: sessionmaker[Session] | None = None,
    loader: LoaderFactory = db_loader,
) -> str:
    factory = factory or session_factory()
    with factory() as session:
        opt = session.get(Optimisation, optimisation_id)
        if opt is None:
            return "missing"
        if opt.status not in ACTIVE:
            return opt.status
        opt.stage = "finalizing"
        session.commit()
        try:
            opt.result = (
                _finalize_walk_forward(session, opt, loader)
                if opt.kind == "walk_forward"
                else _finalize_grid(opt)
            )
            opt.status, opt.stage = "succeeded", "done"
            opt.holdout_status = "hidden" if opt.params["periods"]["holdout"] else "none"
        except Exception as exc:
            log.exception("optimisation %s failed", optimisation_id)
            session.rollback()
            opt = session.get(Optimisation, optimisation_id)
            assert opt is not None
            opt.status, opt.stage, opt.error = "failed", "failed", f"{type(exc).__name__}: {exc}"
        opt.finished_at = _now()
        session.commit()
        return opt.status


def _finalize_grid(opt: Optimisation) -> dict[str, Any]:
    s = get_settings()
    ranges = _ranges(opt)
    trials = [t for t in opt.trials if t.window == -1]
    points = _points(trials, ranges)
    failed = sum(t.status == "failed" for t in trials)
    shape = tuple(r.count() for r in ranges)
    label = OBJECTIVE_LABELS[opt.params["objective"]]
    warnings = grid_warnings(points, shape, s.min_trades_to_trust, label, failed)
    best = best_point(points)
    best_trial = _by_index(trials, ranges)[best.index] if best else None
    return {
        "best": {"values": best_trial.values, "metrics": best_trial.metrics}
        if best_trial
        else None,
        "warnings": [w.as_dict() for w in warnings],
        "failed_trials": failed,
    }


def _finalize_walk_forward(
    session: Session, opt: Optimisation, loader: LoaderFactory
) -> dict[str, Any]:
    s = get_settings()
    ranges = _ranges(opt)
    shape = tuple(r.count() for r in ranges)
    windows_out: list[dict[str, Any]] = []
    curves: list[pd.Series] = []
    chosen: list[tuple[int, ...]] = []
    is_obj: list[float | None] = []
    oos_obj: list[float | None] = []
    oos_trades = 0
    isolated = 0
    load = loader(session, opt.owner_id)
    for w in opt.params["periods"]["windows"]:
        trials = [t for t in opt.trials if t.window == w["index"]]
        points = _points(trials, ranges)
        best = best_point(points)
        entry: dict[str, Any] = {
            "index": w["index"],
            "in_sample": w["in_sample"],
            "out_of_sample": w["out_of_sample"],
            "values": None,
            "in_sample_metrics": None,
            "out_of_sample_metrics": None,
            "isolated_peak": False,
        }
        if best is not None:
            trial = _by_index(trials, ranges)[best.index]
            spec = assign(opt.version.spec, ranges, _values(trial.values))
            metrics, equity = evaluate(
                spec,
                _period(w["out_of_sample"]),
                load,
                objective=opt.params["objective"],
                fill_mode=opt.params.get("fill_mode", "next_open"),
            )
            lone, _ = is_isolated_peak(points, best)
            isolated += lone
            chosen.append(best.index)
            is_obj.append(best.objective)
            oos_obj.append(metrics.objective)
            oos_trades += metrics.trades
            curves.append(equity)
            entry |= {
                "values": trial.values,
                "in_sample_metrics": trial.metrics,
                "out_of_sample_metrics": metrics.as_dict(),
                "isolated_peak": lone,
            }
        windows_out.append(entry)
    initial = float(opt.version.spec["backtest"]["initial_capital"])
    combined = combine_equity(curves, initial)
    warnings = walk_forward_warnings(
        is_obj, oos_obj, oos_trades, s.min_trades_to_trust, chosen, shape, isolated
    )
    ins = [v for v in is_obj if v is not None]
    outs = [v for v in oos_obj if v is not None]
    efficiency = (
        statistics.fmean(outs) / statistics.fmean(ins)
        if ins and outs and statistics.fmean(ins) > 0
        else None
    )
    last = next((x for x in reversed(windows_out) if x["values"] is not None), None)
    return {
        "best": {"values": last["values"], "metrics": last["in_sample_metrics"]} if last else None,
        "windows": windows_out,
        "out_of_sample": _series_stats(combined, oos_trades),
        "out_of_sample_equity": _curve(combined),
        "efficiency": efficiency,
        "warnings": [w.as_dict() for w in warnings],
        "failed_trials": sum(t.status == "failed" for t in opt.trials),
    }


# ------------------------------------------------------------------ holdout


def reveal_holdout(
    optimisation_id: int,
    factory: sessionmaker[Session] | None = None,
    loader: LoaderFactory = db_loader,
) -> str:
    """Backtest the recommended parameters on the holdout (the first time anything reads it)."""
    factory = factory or session_factory()
    with factory() as session:
        opt = session.get(Optimisation, optimisation_id)
        if opt is None or opt.holdout_status != "running":
            return "skipped"
        try:
            best = (opt.result or {}).get("best")
            if not best:
                raise ValueError("no recommended parameters to test")
            holdout = _period(opt.params["periods"]["holdout"])
            spec = assign(opt.version.spec, _ranges(opt), _values(best["values"]))
            metrics, equity = evaluate(
                spec,
                holdout,
                loader(session, opt.owner_id),
                objective=opt.params["objective"],
                fill_mode=opt.params.get("fill_mode", "next_open"),
            )
            opt.holdout_result = {
                "values": best["values"],
                "metrics": metrics.as_dict(),
                "equity": _curve(equity),
                "low_trades": metrics.trades < get_settings().min_trades_to_trust,
            }
            opt.holdout_status, opt.holdout_revealed_at = "revealed", _now()
        except Exception as exc:
            log.exception("holdout of optimisation %s failed", optimisation_id)
            session.rollback()
            opt = session.get(Optimisation, optimisation_id)
            assert opt is not None
            opt.holdout_status = "failed"
            opt.holdout_result = {"error": f"{type(exc).__name__}: {exc}"}
        session.commit()
        return opt.holdout_status


# ------------------------------------------------------------------ bookkeeping


def progress(session: Session, opt: Optimisation) -> tuple[int, int]:
    """(finished trials, all trials)."""
    done, total = session.execute(
        select(
            func.count().filter(OptimisationTrial.status.in_(("succeeded", "failed"))),
            func.count(),
        ).where(OptimisationTrial.optimisation_id == opt.id)
    ).one()
    return int(done), int(total)


def active_optimisations(session: Session, owner_id: int) -> int:
    return int(
        session.scalar(
            select(func.count()).where(
                Optimisation.owner_id == owner_id, Optimisation.status.in_(ACTIVE)
            )
        )
        or 0
    )


def expire_stale_optimisations(session: Session, owner_id: int) -> None:
    """Fail optimisations whose workers evidently died (no finish within a generous bound)."""
    s = get_settings()
    trials = s.max_optimisation_trials
    limit = dt.timedelta(seconds=s.job_timeout_seconds * 4 + trials * 5)
    now = _now()
    session.execute(
        update(Optimisation)
        .where(
            Optimisation.owner_id == owner_id,
            Optimisation.status.in_(ACTIVE),
            or_(
                Optimisation.started_at < now - limit,
                Optimisation.created_at < now - limit - dt.timedelta(hours=1),
            ),
        )
        .values(
            status="failed",
            stage="failed",
            error="the job was lost (worker stopped or timed out)",
            finished_at=now,
        )
    )
    session.commit()


__all__ = [
    "HoldoutEnqueue",
    "OptimiseEnqueue",
    "TrialMetrics",
    "active_optimisations",
    "expire_stale_optimisations",
    "finalize",
    "progress",
    "reveal_holdout",
    "run_trial",
]
