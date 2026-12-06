"""Shared building blocks for the strategy spec."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

SPEC_VERSION = "1.0"


class SpecModel(BaseModel):
    """Base for every spec node: unknown keys are rejected, instances are immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


ClockTime = Annotated[
    str,
    StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$"),
]
"""Exchange-local (IST) wall-clock time as "HH:MM". Zero-padded, so strings compare correctly."""

PriceField = Literal["open", "high", "low", "close", "volume"]

Timeframe = Literal["1m", "3m", "5m", "15m", "30m", "1h", "1d"]

TIMEFRAME_MINUTES: dict[str, int] = {
    "1m": 1,
    "3m": 3,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "1d": 375,  # one full NSE session (09:15-15:30)
}

MARKET_OPEN: str = "09:15"
MARKET_CLOSE: str = "15:30"

MAX_OFFSET = 1000
"""Largest allowed "N bars ago" offset."""


def is_intraday(timeframe: str) -> bool:
    return timeframe != "1d"


def clock_to_minutes(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)
