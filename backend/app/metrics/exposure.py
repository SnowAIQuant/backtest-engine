"""Exposure: share of bars during which a position was held."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence

import numpy as np
import pandas as pd

from app.engine.models import Trade


def _ns(value: dt.datetime) -> int:
    return int(pd.Timestamp(value).tz_convert("UTC").value)


def time_in_market(equity_curve: pd.DataFrame, trades: Sequence[Trade]) -> float:
    """Fraction of equity-curve bars during which at least one position was open at any
    point of the bar (entry_time <= bar <= exit_time); overlapping positions count once."""
    if equity_curve.empty:
        return 0.0
    ts = np.array([t.value for t in pd.to_datetime(equity_curve["ts"], utc=True)], dtype=np.int64)
    held = np.zeros(len(ts), dtype=bool)
    for t in trades:
        held |= (ts >= _ns(t.entry_time)) & (ts <= _ns(t.exit_time))
    return float(held.mean())
