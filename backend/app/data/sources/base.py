"""The DataSource interface. Add broker/vendor feeds by implementing ``DataSource``."""

from __future__ import annotations

import datetime as dt
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import pandas as pd

from app.data.types import CorporateAction, InstrumentInfo
from app.spec.base import Timeframe


@dataclass(frozen=True)
class FetchRequest:
    symbol: str
    """Source-specific symbol, e.g. ``RELIANCE.NS`` for yfinance."""
    timeframe: Timeframe
    start: dt.date
    end: dt.date | None = None
    """Inclusive. None means up to the latest available bar."""


@dataclass
class FetchResult:
    instrument: InstrumentInfo
    bars: pd.DataFrame
    """Raw (unadjusted) bars, normalised: ``BAR_COLUMNS``, UTC ``ts``, sorted."""
    actions: list[CorporateAction] = field(default_factory=list)
    source: str = ""
    actions_source: str = ""
    """Where ``actions`` came from, if not ``source``."""


class DataSource(ABC):
    name: str
    supported_timeframes: frozenset[str]

    @abstractmethod
    def fetch(self, request: FetchRequest) -> FetchResult:
        """Return raw bars and any corporate actions for the request."""

    def check_timeframe(self, timeframe: str) -> None:
        if timeframe not in self.supported_timeframes:
            raise ValueError(
                f"{self.name} does not provide {timeframe} bars; "
                f"supported: {sorted(self.supported_timeframes)}"
            )
