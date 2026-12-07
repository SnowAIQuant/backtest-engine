"""Drawdowns: the series, the worst one (in % and in rupees) and how long they last."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class DrawdownStats:
    max_drawdown_pct: float  # most negative (equity / running peak - 1), e.g. -0.10
    max_drawdown_value: float  # largest fall from a running peak, in rupees (positive)
    peak_date: dt.date | None  # peak before the max % drawdown
    trough_date: dt.date | None
    recovery_date: dt.date | None  # first date back at/above that peak; None if not yet
    longest_duration_days: int  # calendar days, peak to recovery (or to the end)
    longest_duration_periods: int  # same, counted in observations
    current_drawdown_pct: float


def drawdown_series(equity: pd.Series) -> pd.Series:
    """equity / running peak - 1 (0 at new highs, negative below)."""
    peak = equity.cummax()
    return equity / peak - 1


def drawdown_stats(equity: pd.Series) -> DrawdownStats:
    if len(equity) == 0:
        return DrawdownStats(0.0, 0.0, None, None, None, 0, 0, 0.0)
    values = equity.to_numpy(dtype=float)
    dates = list(equity.index)
    peak = np.maximum.accumulate(values)
    dd = values / peak - 1
    trough = int(np.argmin(dd))
    max_pct = float(dd[trough])
    peak_i = int(np.argmax(values[: trough + 1])) if max_pct < 0 else trough
    recovery = None
    if max_pct < 0:
        later = np.flatnonzero(values[trough:] >= values[peak_i])
        recovery = dates[trough + int(later[0])] if later.size else None

    # Longest underwater stretch: from the last peak to the first value back at/above it.
    longest_days = longest_periods = 0
    start: int | None = None
    for i in range(len(values)):
        underwater = dd[i] < 0
        if underwater and start is None:
            start = i - 1  # the peak
        if start is not None and (not underwater or i == len(values) - 1):
            end = i
            days = (dates[end] - dates[start]).days
            longest_days = max(longest_days, days)
            longest_periods = max(longest_periods, end - start)
            if not underwater:
                start = None
    return DrawdownStats(
        max_drawdown_pct=max_pct,
        max_drawdown_value=float(np.max(peak - values)),
        peak_date=dates[peak_i] if max_pct < 0 else None,
        trough_date=dates[trough] if max_pct < 0 else None,
        recovery_date=recovery,
        longest_duration_days=longest_days,
        longest_duration_periods=longest_periods,
        current_drawdown_pct=float(dd[-1]),
    )
