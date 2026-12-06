"""CSV importer.

Expected columns (case-insensitive): a time column named ``date``, ``datetime``,
``timestamp`` or ``ts``, then ``open``, ``high``, ``low``, ``close``, ``volume``.
Times are bar *open* times. Naive times are read in ``tz`` (default Asia/Kolkata).
For daily files a plain date is enough; it is stamped at the 09:15 IST session open.
Prices must be raw (unadjusted).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from app.data.calendar import IST, SESSION_OPEN
from app.data.sources.base import DataSource, FetchRequest, FetchResult
from app.data.types import Exchange, InstrumentInfo, Segment, normalize_bars
from app.spec.base import TIMEFRAME_MINUTES

TIME_COLUMNS = ("ts", "timestamp", "datetime", "date")


class CsvSource(DataSource):
    name = "csv"
    supported_timeframes = frozenset(TIMEFRAME_MINUTES)

    def __init__(
        self,
        path: Path,
        *,
        exchange: Exchange = "NSE",
        segment: Segment = "EQ",
        tz: str = "Asia/Kolkata",
    ) -> None:
        self.path = path
        self.exchange = exchange
        self.segment = segment
        self.tz = tz

    def fetch(self, request: FetchRequest) -> FetchResult:
        self.check_timeframe(request.timeframe)
        df = pd.read_csv(self.path)
        df.columns = [str(c).strip().lower() for c in df.columns]
        time_col = next((c for c in TIME_COLUMNS if c in df.columns), None)
        if time_col is None:
            raise ValueError(f"{self.path}: no time column (expected one of {TIME_COLUMNS})")
        ts = pd.to_datetime(df[time_col])
        ts = ts.dt.tz_localize(self.tz) if ts.dt.tz is None else ts
        ts = ts.dt.tz_convert(IST)
        if request.timeframe == "1d":
            ts = ts.dt.normalize() + pd.Timedelta(
                hours=SESSION_OPEN.hour, minutes=SESSION_OPEN.minute
            )
        df["ts"] = ts
        bars = normalize_bars(df)
        start = pd.Timestamp(request.start, tz=IST)
        mask = bars["ts"] >= start
        if request.end is not None:
            mask &= bars["ts"] < pd.Timestamp(request.end, tz=IST) + pd.Timedelta(days=1)
        info = InstrumentInfo(self.exchange, request.symbol.upper(), self.segment)
        return FetchResult(info, bars[mask].reset_index(drop=True), [], source=self.name)
