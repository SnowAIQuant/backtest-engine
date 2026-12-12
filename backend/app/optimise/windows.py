"""Splitting a date range into a holdout and walk-forward windows (calendar days, inclusive).

Every in-sample period ends the day before its out-of-sample period starts, and everything
used for optimisation ends before the holdout starts. Bars before a period's start are only
used to warm indicators up (as in any backtest); bars after its end are never loaded.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

DAY = dt.timedelta(days=1)
MIN_PERIOD_DAYS = 20


@dataclass(frozen=True)
class Period:
    start: dt.date
    end: dt.date  # inclusive

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def as_dict(self) -> dict[str, str]:
        return {"start": self.start.isoformat(), "end": self.end.isoformat()}


@dataclass(frozen=True)
class Window:
    index: int
    in_sample: Period
    out_of_sample: Period


def holdout_split(period: Period, percent: float) -> tuple[Period, Period | None]:
    """(period used for optimisation, holdout = the last ``percent`` % of days, or None)."""
    if percent <= 0:
        return period, None
    if percent >= 100:
        raise ValueError("the holdout must be less than 100% of the period")
    held = round(period.days * percent / 100)
    train = Period(period.start, period.end - dt.timedelta(days=held))
    holdout = Period(train.end + DAY, period.end)
    if min(train.days, holdout.days) < MIN_PERIOD_DAYS:
        raise ValueError(
            f"with a {percent:g}% holdout, the optimisation period ({train.days} days) or the "
            f"holdout ({holdout.days} days) is shorter than {MIN_PERIOD_DAYS} days"
        )
    return train, holdout


def walk_forward_windows(
    period: Period, windows: int, in_sample_percent: float, anchored: bool = False
) -> list[Window]:
    """``windows`` consecutive out-of-sample periods that tile the end of ``period``, each
    preceded by an in-sample period (rolling: a fixed length; anchored: from the start).

    With in-sample share p, each in-sample period is p / (100 - p) times an out-of-sample one.
    """
    if windows < 1:
        raise ValueError("at least one window")
    if not 0 < in_sample_percent < 100:
        raise ValueError("the in-sample share must be between 0 and 100%")
    ratio = in_sample_percent / (100 - in_sample_percent)
    oos_days = int(period.days // (ratio + windows))
    is_days = period.days - windows * oos_days
    if min(oos_days, is_days) < MIN_PERIOD_DAYS:
        raise ValueError(
            f"{windows} windows leave {oos_days} out-of-sample and {is_days} in-sample days; "
            f"each needs at least {MIN_PERIOD_DAYS}. Use fewer windows or a longer period."
        )
    out: list[Window] = []
    for i in range(windows):
        oos_start = period.start + dt.timedelta(days=is_days + i * oos_days)
        oos_end = oos_start + dt.timedelta(days=oos_days - 1)
        is_start = period.start if anchored else oos_start - dt.timedelta(days=is_days)
        out.append(Window(i, Period(is_start, oos_start - DAY), Period(oos_start, oos_end)))
    return out
