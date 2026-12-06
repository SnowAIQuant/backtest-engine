"""Core data types shared by sources, storage, checks and the engine.

Bar frames are pandas DataFrames with exactly the columns in ``BAR_COLUMNS``:
``ts`` is the bar's *open* time as a tz-aware UTC timestamp; frames are sorted by ``ts``.
A daily bar's ``ts`` is the session open (09:15 IST) of its trading date.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Literal

import pandas as pd

from app.spec.base import Timeframe

BAR_COLUMNS = ["ts", "open", "high", "low", "close", "volume"]
PRICE_COLUMNS = ["open", "high", "low", "close"]

Exchange = Literal["NSE", "BSE"]
Segment = Literal["EQ", "INDEX"]
"""Instrument segment. Extension point: "FUT" / "OPT" for F&O."""

ActionKind = Literal["split", "bonus", "dividend"]

TIMEFRAMES: tuple[Timeframe, ...] = ("1m", "3m", "5m", "15m", "30m", "1h", "1d")


@dataclass(frozen=True, slots=True)
class InstrumentInfo:
    exchange: Exchange
    symbol: str
    segment: Segment
    name: str = ""
    tick_size: float = 0.05
    lot_size: int = 1

    @property
    def key(self) -> str:
        return f"{self.exchange}:{self.symbol}"


@dataclass(frozen=True, slots=True)
class CorporateAction:
    """A corporate action, as announced.

    - split: ``ratio_new`` new shares for every ``ratio_old`` old shares (FV 10 -> 2 is 5:1).
    - bonus: ``ratio_new`` bonus shares for every ``ratio_old`` held (1:1 doubles the count).
    - dividend: ``amount`` INR per share (recorded, not used for price adjustment).
    """

    ex_date: dt.date
    kind: ActionKind
    ratio_new: float | None = None
    ratio_old: float | None = None
    amount: float | None = None

    def __post_init__(self) -> None:
        if self.kind in ("split", "bonus"):
            if not (
                self.ratio_new and self.ratio_old and self.ratio_new > 0 and self.ratio_old > 0
            ):
                raise ValueError(
                    f"{self.kind} on {self.ex_date} needs positive ratio_new/ratio_old"
                )
        elif self.amount is None or self.amount < 0:
            raise ValueError(f"dividend on {self.ex_date} needs a non-negative amount")

    @property
    def price_factor(self) -> float:
        """Multiplier applied to prices of bars *before* ``ex_date`` to make them comparable."""
        if self.kind == "split":
            assert self.ratio_new and self.ratio_old
            return self.ratio_old / self.ratio_new
        if self.kind == "bonus":
            assert self.ratio_new and self.ratio_old
            return self.ratio_old / (self.ratio_old + self.ratio_new)
        return 1.0


@dataclass(frozen=True, slots=True)
class Bar:
    instrument: str
    """Instrument key, e.g. ``NSE:RELIANCE``."""
    ts: dt.datetime
    """Bar open time, UTC."""
    open: float
    high: float
    low: float
    close: float
    volume: float


def empty_bars() -> pd.DataFrame:
    df = pd.DataFrame({c: pd.Series(dtype="float64") for c in BAR_COLUMNS})
    df["ts"] = pd.Series(dtype="datetime64[ns, UTC]")
    return df[BAR_COLUMNS]


def normalize_bars(df: pd.DataFrame) -> pd.DataFrame:
    """Select ``BAR_COLUMNS``, coerce dtypes, make ``ts`` UTC, sort by time."""
    missing = [c for c in BAR_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"bar frame is missing columns: {missing}")
    out = df[BAR_COLUMNS].copy()
    ts = pd.to_datetime(out["ts"])
    if ts.dt.tz is None:
        raise ValueError("bar timestamps must be timezone-aware")
    out["ts"] = ts.dt.tz_convert("UTC")
    for c in [*PRICE_COLUMNS, "volume"]:
        out[c] = pd.to_numeric(out[c]).astype("float64")
    return out.sort_values("ts", kind="stable").reset_index(drop=True)
