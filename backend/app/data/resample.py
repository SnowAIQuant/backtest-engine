"""Build higher-timeframe bars from lower-timeframe bars, session by session.

Intraday buckets are anchored at the 09:15 IST session open, so 1h bars are 09:15, 10:15,
..., 15:15 (the last one is 15 minutes long), matching Indian broker charts. A bucket never
spans two trading days, and bars outside the regular session are rejected rather than
silently merged into a neighbouring bucket.
"""

import pandas as pd

from app.data.calendar import IST, SESSION_MINUTES, SESSION_OPEN
from app.data.types import BAR_COLUMNS, empty_bars
from app.spec.base import TIMEFRAME_MINUTES

_OPEN_MINUTE = SESSION_OPEN.hour * 60 + SESSION_OPEN.minute


def can_resample(source: str, target: str) -> bool:
    if source == "1d" or source == target:
        return False
    if target == "1d":
        return True
    s, t = TIMEFRAME_MINUTES[source], TIMEFRAME_MINUTES[target]
    return t > s and t % s == 0


def resample_bars(bars: pd.DataFrame, source: str, target: str) -> pd.DataFrame:
    """Aggregate ``bars`` (timeframe ``source``) into ``target`` bars.

    open = first, high = max, low = min, close = last, volume = sum.
    """
    if not can_resample(source, target):
        raise ValueError(f"cannot build {target} bars from {source} bars")
    if bars.empty:
        return empty_bars()

    local = bars["ts"].dt.tz_convert(IST)
    minute_of_session = local.dt.hour * 60 + local.dt.minute - _OPEN_MINUTE
    outside = (minute_of_session < 0) | (minute_of_session >= SESSION_MINUTES)
    if outside.any():
        first = bars.loc[outside, "ts"].iloc[0]
        raise ValueError(
            f"{int(outside.sum())} bar(s) fall outside the 09:15-15:30 IST session "
            f"(first at {first.tz_convert(IST)}); clean the data before resampling"
        )
    step = TIMEFRAME_MINUTES[source]
    misaligned = minute_of_session % step != 0
    if misaligned.any():
        first = bars.loc[misaligned, "ts"].iloc[0]
        raise ValueError(
            f"{int(misaligned.sum())} bar(s) are not on the {source} grid from 09:15 IST "
            f"(first at {first.tz_convert(IST)})"
        )

    session_open = local.dt.normalize() + pd.Timedelta(minutes=_OPEN_MINUTE)
    if target == "1d":
        bucket = session_open
    else:
        size = TIMEFRAME_MINUTES[target]
        offset = (minute_of_session // size) * size
        bucket = session_open + pd.to_timedelta(offset, unit="min")

    grouped = (
        bars.assign(bucket=bucket.dt.tz_convert("UTC"))
        .sort_values("ts")
        .groupby("bucket", sort=True)
    )
    out = grouped.agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
    )
    out = out.reset_index().rename(columns={"bucket": "ts"})
    return out[BAR_COLUMNS]
