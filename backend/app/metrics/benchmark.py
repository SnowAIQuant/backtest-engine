"""Benchmark comparison: buy-and-hold of an index over the same days, alpha and beta."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.data.calendar import IST
from app.metrics.drawdown import drawdown_stats
from app.metrics.returns import cagr, daily_rate, sharpe, simple_returns, total_return, volatility


@dataclass(frozen=True)
class BenchmarkComparison:
    name: str
    total_return: float
    cagr: float | None
    volatility: float | None
    sharpe: float | None
    max_drawdown_pct: float
    excess_return: float  # strategy total return - benchmark total return
    alpha: float | None  # annualised Jensen's alpha (periods x daily alpha)
    beta: float | None
    correlation: float | None


def benchmark_equity(bars: pd.DataFrame, strategy_equity: pd.Series) -> pd.Series:
    """Buy-and-hold value of the benchmark on the strategy's dates, starting from the same
    capital. The base price is the benchmark's last close *before* the strategy's first
    day (or that day's open if there is none). Benchmark gaps are forward-filled."""
    dates = pd.to_datetime(bars["ts"], utc=True).dt.tz_convert(IST).dt.date
    closes = pd.Series(bars["close"].to_numpy(dtype=float), index=dates.to_numpy())
    first_day = strategy_equity.index[1]
    before = closes[closes.index < first_day]
    if len(before):
        base = float(before.iloc[-1])
    else:
        on_first = bars[dates.to_numpy() == first_day]
        if on_first.empty:
            raise ValueError(f"benchmark has no data on or before {first_day}")
        base = float(on_first["open"].iloc[0])
    aligned = closes.reindex(list(strategy_equity.index[1:])).ffill().bfill()
    values = np.concatenate([[base], aligned.to_numpy()])
    return pd.Series(values / base * strategy_equity.iloc[0], index=strategy_equity.index)


def alpha_beta(
    strategy: pd.Series, benchmark: pd.Series, risk_free: float, periods_per_year: int
) -> tuple[float | None, float | None, float | None]:
    """(annualised alpha, beta, correlation) from a regression of daily excess returns."""
    if len(strategy) < 2:
        return None, None, None
    rf = daily_rate(risk_free, periods_per_year)
    s, b = strategy.to_numpy() - rf, benchmark.to_numpy() - rf
    var_b = float(np.var(b, ddof=1))
    if var_b == 0:
        return None, None, None
    beta = float(np.cov(s, b, ddof=1)[0, 1] / var_b)
    alpha = float(np.mean(s) - beta * np.mean(b)) * periods_per_year
    sd_s = float(np.std(s, ddof=1))
    corr = float(np.corrcoef(s, b)[0, 1]) if sd_s > 0 else None
    return alpha, beta, corr


def compare(
    name: str,
    strategy_equity: pd.Series,
    bars: pd.DataFrame,
    risk_free: float,
    periods_per_year: int,
) -> BenchmarkComparison:
    bench = benchmark_equity(bars, strategy_equity)
    b_ret, s_ret = simple_returns(bench), simple_returns(strategy_equity)
    alpha, beta, corr = alpha_beta(s_ret, b_ret, risk_free, periods_per_year)
    return BenchmarkComparison(
        name=name,
        total_return=total_return(bench),
        cagr=cagr(bench),
        volatility=volatility(b_ret, periods_per_year),
        sharpe=sharpe(b_ret, risk_free, periods_per_year),
        max_drawdown_pct=drawdown_stats(bench).max_drawdown_pct,
        excess_return=total_return(strategy_equity) - total_return(bench),
        alpha=alpha,
        beta=beta,
        correlation=corr,
    )
