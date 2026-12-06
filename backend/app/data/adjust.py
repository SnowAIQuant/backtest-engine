"""Split/bonus price adjustment. Raw bars are stored; adjusted bars are computed on request.

A split or bonus with ex-date D affects every bar whose trading date is before D:
prices are multiplied by the action's ``price_factor`` and volume divided by it, so the
whole series is expressed in today's share count. Dividends are not adjusted for.
"""

from collections.abc import Iterable

import numpy as np
import pandas as pd

from app.data.calendar import IST
from app.data.types import PRICE_COLUMNS, CorporateAction


def adjustment_factors(ts: pd.Series, actions: Iterable[CorporateAction]) -> np.ndarray:
    """Cumulative price factor for each timestamp in ``ts`` (UTC)."""
    dates = ts.dt.tz_convert(IST).dt.date.to_numpy()
    factors = np.ones(len(ts), dtype="float64")
    for action in actions:
        if action.kind == "dividend":
            continue
        factors[dates < action.ex_date] *= action.price_factor
    return factors


def adjust_bars(bars: pd.DataFrame, actions: Iterable[CorporateAction]) -> pd.DataFrame:
    """Return a split/bonus-adjusted copy of a raw bar frame."""
    factors = adjustment_factors(bars["ts"], actions)
    out = bars.copy()
    for column in PRICE_COLUMNS:
        out[column] = out[column] * factors
    out["volume"] = out["volume"] / factors
    return out
