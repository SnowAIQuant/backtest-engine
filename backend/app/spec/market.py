"""What is traded and when: universe and session rules."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.spec.base import MARKET_CLOSE, MARKET_OPEN, ClockTime, SpecModel

Symbol = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9&\-_.]{0,29}$")]


class EquityInstrument(SpecModel):
    """A cash-market stock. Futures/options will be added as further ``type`` variants."""

    type: Literal["equity"]
    exchange: Literal["NSE", "BSE"]
    symbol: Symbol = Field(description="Exchange trading symbol, upper case, e.g. RELIANCE, M&M")


# Extension point: add FutureInstrument / OptionInstrument here for F&O.
Instrument = Annotated[EquityInstrument, Field(discriminator="type")]

# Extension point: F&O segments ("futures", "options") will be added here.
Segment = Literal["equity_intraday", "equity_delivery"]


class Universe(SpecModel):
    instruments: list[Instrument] = Field(min_length=1, max_length=200)
    segment: Segment

    @field_validator("instruments")
    @classmethod
    def _unique(cls, value: list[EquityInstrument]) -> list[EquityInstrument]:
        seen: set[tuple[str, str]] = set()
        for inst in value:
            key = (inst.exchange, inst.symbol)
            if key in seen:
                raise ValueError(f"instrument {inst.exchange}:{inst.symbol} is listed twice")
            seen.add(key)
        return value


class TradingWindow(SpecModel):
    """Bars outside [start, end] are not evaluated for signals."""

    start: ClockTime
    end: ClockTime

    @model_validator(mode="after")
    def _within_market_hours(self) -> TradingWindow:
        if not self.start < self.end:
            raise ValueError(f"window start {self.start} must be before end {self.end}")
        if self.start < MARKET_OPEN or self.end > MARKET_CLOSE:
            raise ValueError(
                f"window {self.start}-{self.end} must lie within market hours "
                f"{MARKET_OPEN}-{MARKET_CLOSE}"
            )
        return self


class Session(SpecModel):
    """Intraday session rules. Only valid with intraday timeframes."""

    trading_window: TradingWindow = Field(
        default_factory=lambda: TradingWindow(start=MARKET_OPEN, end=MARKET_CLOSE)
    )
    no_new_entries_after: ClockTime | None = None
    max_trades_per_day: int | None = Field(default=None, ge=1, le=1000, strict=True)

    @model_validator(mode="after")
    def _entry_cutoff_in_window(self) -> Session:
        cutoff = self.no_new_entries_after
        w = self.trading_window
        if cutoff is not None and not (w.start < cutoff <= w.end):
            raise ValueError(
                f"no_new_entries_after {cutoff} must be after window start {w.start} "
                f"and no later than window end {w.end}"
            )
        return self
