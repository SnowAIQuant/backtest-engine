"""One backtest of a spec over one period, reduced to the numbers an optimisation compares.

The spec's ``backtest`` dates are set to the period, and the bars handed to the engine are cut
at the end of the period here as well, whatever the loader returned: no bar after ``period.end``
can reach a trial (tests/optimise/test_leakage.py).
"""

from __future__ import annotations

import copy
import datetime as dt
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any, Literal

import pandas as pd

from app.data.calendar import IST
from app.data.types import InstrumentInfo
from app.engine.backtest import run_backtest
from app.engine.compiler import compile_strategy
from app.metrics import compute_metrics
from app.optimise.windows import DAY, Period
from app.spec import StrategySpec, parse_strategy

Objective = Literal["sharpe", "cagr", "total_return", "calmar"]
OBJECTIVES: tuple[Objective, ...] = ("sharpe", "cagr", "total_return", "calmar")

Loader = Callable[[StrategySpec, int], tuple[dict[str, pd.DataFrame], dict[str, InstrumentInfo]]]


@dataclass
class TrialMetrics:
    objective: float | None  # None = undefined (e.g. Sharpe with no trades)
    total_return: float
    cagr: float | None
    sharpe: float | None
    calmar: float | None
    max_drawdown: float
    trades: int
    win_rate: float | None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def with_period(spec: dict[str, Any], period: Period) -> dict[str, Any]:
    out = copy.deepcopy(spec)
    out["backtest"] = {
        **out["backtest"],
        "start_date": period.start.isoformat(),
        "end_date": period.end.isoformat(),
    }
    return out


def cut_after(data: dict[str, pd.DataFrame], last_day: dt.date) -> dict[str, pd.DataFrame]:
    """Only bars that open before the day after ``last_day`` (IST)."""
    limit = pd.Timestamp(last_day + DAY, tz=IST).tz_convert("UTC")
    return {k: f[f["ts"] < limit] for k, f in data.items()}


def evaluate(
    spec_data: dict[str, Any],
    period: Period,
    loader: Loader,
    *,
    objective: Objective,
    fill_mode: Literal["next_open", "signal_close"] = "next_open",
) -> tuple[TrialMetrics, pd.Series]:
    """Backtest ``spec_data`` over ``period``; returns its metrics and daily equity."""
    spec = parse_strategy(with_period(spec_data, period))
    data, infos = loader(spec, compile_strategy(spec).warmup_bars)
    result = run_backtest(spec, cut_after(data, period.end), infos, fill_mode=fill_mode)
    m = compute_metrics(result)
    values = {
        "sharpe": m.sharpe,
        "cagr": m.cagr,
        "total_return": m.total_return,
        "calmar": m.calmar,
    }
    return (
        TrialMetrics(
            objective=_finite(values[objective]),
            total_return=m.total_return,
            cagr=_finite(m.cagr),
            sharpe=_finite(m.sharpe),
            calmar=_finite(m.calmar),
            max_drawdown=m.drawdown.max_drawdown_pct,
            trades=m.trades.count,
            win_rate=m.trades.win_rate,
        ),
        m.equity,
    )


def _finite(v: float | None) -> float | None:
    return None if v is None or v != v or v in (float("inf"), float("-inf")) else float(v)
