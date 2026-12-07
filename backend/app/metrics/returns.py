"""Daily equity, returns and risk-adjusted return ratios.

Every strategy, whatever its bar size, is measured on **daily** returns: equity is reduced
to one value per IST trading day (the day's last bar), with the initial capital placed on
the day before the first bar. Ratios are annualised with ``periods_per_year`` (252).
"""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pandas as pd

from app.data.calendar import IST


def daily_equity(equity_curve: pd.DataFrame, initial_capital: float) -> pd.Series:
    """Equity at the end of each IST trading day, indexed by date, starting with the initial
    capital on the day before the first bar."""
    if equity_curve.empty:
        return pd.Series(dtype=float)
    dates = pd.to_datetime(equity_curve["ts"], utc=True).dt.tz_convert(IST).dt.date
    daily = equity_curve.groupby(dates.to_numpy())["equity"].last().astype(float)
    first: dt.date = daily.index[0]
    start = pd.Series([float(initial_capital)], index=[first - dt.timedelta(days=1)])
    return pd.concat([start, daily])


def simple_returns(equity: pd.Series) -> pd.Series:
    return equity.pct_change().iloc[1:]


def total_return(equity: pd.Series) -> float:
    return float(equity.iloc[-1] / equity.iloc[0] - 1) if len(equity) > 1 else 0.0


def years_between(start: dt.date, end: dt.date) -> float:
    return (end - start).days / 365.25


def cagr(equity: pd.Series) -> float | None:
    """Compound annual growth rate over the calendar span of ``equity`` (index = dates)."""
    if len(equity) < 2:
        return None
    years = years_between(equity.index[0], equity.index[-1])
    if years <= 0 or equity.iloc[0] <= 0:
        return None
    ratio = float(equity.iloc[-1] / equity.iloc[0])
    return ratio ** (1 / years) - 1 if ratio > 0 else -1.0


def daily_rate(annual_rate: float, periods_per_year: int) -> float:
    """Per-period rate that compounds to ``annual_rate``."""
    return float((1 + annual_rate) ** (1 / periods_per_year) - 1)


def volatility(returns: pd.Series, periods_per_year: int) -> float | None:
    """Annualised standard deviation (sample, ddof=1)."""
    if len(returns) < 2:
        return None
    return float(returns.std(ddof=1) * math.sqrt(periods_per_year))


def sharpe(returns: pd.Series, risk_free: float, periods_per_year: int) -> float | None:
    """mean(excess) / std(returns) x sqrt(periods); excess = return - per-period risk-free."""
    if len(returns) < 2:
        return None
    sd = float(returns.std(ddof=1))
    if sd == 0:
        return None
    excess = returns - daily_rate(risk_free, periods_per_year)
    return float(excess.mean() / sd * math.sqrt(periods_per_year))


def sortino(returns: pd.Series, risk_free: float, periods_per_year: int) -> float | None:
    """mean(excess) / downside deviation x sqrt(periods). Downside deviation is the root mean
    square of the negative excess returns over *all* periods (target = risk-free rate)."""
    if len(returns) < 2:
        return None
    excess = returns - daily_rate(risk_free, periods_per_year)
    downside = float(np.sqrt(np.mean(np.minimum(excess.to_numpy(), 0.0) ** 2)))
    if downside == 0:
        return None
    return float(excess.mean() / downside * math.sqrt(periods_per_year))


def calmar(cagr_value: float | None, max_drawdown_pct: float) -> float | None:
    """CAGR / |max drawdown| (both as fractions)."""
    if cagr_value is None or max_drawdown_pct == 0:
        return None
    return cagr_value / abs(max_drawdown_pct)
