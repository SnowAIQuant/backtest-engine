"""All metrics for one backtest result."""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
from dataclasses import dataclass
from typing import Any

import pandas as pd

from app.core.config import get_settings
from app.engine.models import BacktestResult
from app.metrics.benchmark import BenchmarkComparison, compare
from app.metrics.drawdown import DrawdownStats, drawdown_series, drawdown_stats
from app.metrics.exposure import time_in_market
from app.metrics.periods import monthly_returns, yearly_returns
from app.metrics.returns import (
    cagr,
    calmar,
    daily_equity,
    sharpe,
    simple_returns,
    sortino,
    total_return,
    volatility,
)
from app.metrics.trades import TradeStats, trade_stats


@dataclass(frozen=True)
class Metrics:
    """Ratios are fractions (0.12 = 12%). ``None`` means undefined (e.g. zero volatility)."""

    start: dt.date | None  # first trading day measured
    end: dt.date | None
    trading_days: int
    risk_free_rate: float
    initial_capital: float
    final_equity: float
    total_return: float
    cagr: float | None
    volatility: float | None
    sharpe: float | None
    sortino: float | None
    calmar: float | None
    drawdown: DrawdownStats
    trades: TradeStats
    time_in_market: float
    benchmark: BenchmarkComparison | None
    equity: pd.Series  # daily, index = date (first value = initial capital)
    drawdown_series: pd.Series  # daily
    monthly_returns: pd.DataFrame  # years x Jan..Dec + Year
    yearly_returns: pd.Series

    def as_dict(self) -> dict[str, Any]:
        """JSON-friendly scalars (series and tables left out)."""
        out: dict[str, Any] = {}
        for f in dataclasses.fields(self):
            value = getattr(self, f.name)
            if isinstance(value, pd.Series | pd.DataFrame):
                continue
            if dataclasses.is_dataclass(value) and not isinstance(value, type):
                value = {k: _plain(v) for k, v in dataclasses.asdict(value).items()}
            out[f.name] = _plain(value)
        return out


def _plain(v: Any) -> Any:
    if isinstance(v, dt.timedelta):
        return v.total_seconds()
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, float) and not math.isfinite(v):
        return None if math.isnan(v) else ("inf" if v > 0 else "-inf")
    return v


def compute_metrics(
    result: BacktestResult,
    benchmark_bars: pd.DataFrame | None = None,
    *,
    benchmark_name: str = "NSE:NIFTY50",
    risk_free_rate: float | None = None,
    periods_per_year: int | None = None,
) -> Metrics:
    settings = get_settings()
    rf = settings.risk_free_rate if risk_free_rate is None else risk_free_rate
    ppy = settings.trading_days_per_year if periods_per_year is None else periods_per_year
    equity = daily_equity(result.equity_curve, result.initial_capital)
    returns = simple_returns(equity) if len(equity) else pd.Series(dtype=float)
    dd = drawdown_stats(equity)
    growth = cagr(equity)
    bench = None
    if benchmark_bars is not None and len(equity) > 1:
        bench = compare(benchmark_name, equity, benchmark_bars, rf, ppy)
    return Metrics(
        start=equity.index[1] if len(equity) > 1 else None,
        end=equity.index[-1] if len(equity) > 1 else None,
        trading_days=max(len(equity) - 1, 0),
        risk_free_rate=rf,
        initial_capital=result.initial_capital,
        final_equity=result.final_equity,
        total_return=total_return(equity),
        cagr=growth,
        volatility=volatility(returns, ppy),
        sharpe=sharpe(returns, rf, ppy),
        sortino=sortino(returns, rf, ppy),
        calmar=calmar(growth, dd.max_drawdown_pct),
        drawdown=dd,
        trades=trade_stats(result.trades),
        time_in_market=time_in_market(result.equity_curve, result.trades),
        benchmark=bench,
        equity=equity,
        drawdown_series=drawdown_series(equity) if len(equity) else pd.Series(dtype=float),
        monthly_returns=monthly_returns(equity),
        yearly_returns=yearly_returns(equity),
    )
