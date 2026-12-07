"""Monthly and yearly return tables."""

from __future__ import annotations

import pandas as pd

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _period_returns(equity: pd.Series, freq: str) -> pd.Series:
    """Return per period, each measured from the previous period's last value (the first
    from the starting capital)."""
    idx = pd.DatetimeIndex(pd.to_datetime(list(equity.index)))
    values = pd.Series(equity.to_numpy(dtype=float), index=idx)
    ends = values.iloc[1:].groupby(idx[1:].to_period(freq)).last()
    starts = ends.shift(1)
    starts.iloc[0] = values.iloc[0]
    return ends / starts - 1


def monthly_returns(equity: pd.Series) -> pd.DataFrame:
    """Rows = years, columns = Jan..Dec plus 'Year' (compounded). Missing months are NaN."""
    if len(equity) < 2:
        return pd.DataFrame(columns=[*MONTHS, "Year"])
    monthly = _period_returns(equity, "M")
    periods = pd.PeriodIndex(monthly.index)
    table = pd.DataFrame(
        {"year": periods.year, "month": periods.month, "ret": monthly.to_numpy()}
    ).pivot(index="year", columns="month", values="ret")
    table = table.reindex(columns=range(1, 13))
    table.columns = MONTHS
    table["Year"] = yearly_returns(equity).reindex(table.index)
    table.index.name = None
    return table


def yearly_returns(equity: pd.Series) -> pd.Series:
    if len(equity) < 2:
        return pd.Series(dtype=float)
    yearly = _period_returns(equity, "Y")
    return pd.Series(yearly.to_numpy(), index=pd.PeriodIndex(yearly.index).year)
