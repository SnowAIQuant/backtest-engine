"""Entry and exit rules, including built-in exits (stop, target, trailing, time, square-off)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.spec.base import ClockTime, SpecModel
from app.spec.conditions import Condition


class PctDistance(SpecModel):
    """Distance as a percentage of the entry price (1.5 means 1.5%)."""

    type: Literal["pct"]
    percent: float = Field(gt=0, le=100)


class PointsDistance(SpecModel):
    """Distance in absolute price points (rupees)."""

    type: Literal["points"]
    points: float = Field(gt=0)


class AtrDistance(SpecModel):
    """Distance as a multiple of ATR(period), measured on the entry bar."""

    type: Literal["atr"]
    multiple: float = Field(gt=0, le=50)
    period: int = Field(ge=1, le=500, strict=True)


class RiskRewardDistance(SpecModel):
    """Target distance as a multiple of the stop-loss distance. Requires a stop_loss."""

    type: Literal["risk_reward"]
    ratio: float = Field(gt=0, le=50)


StopDistance = Annotated[PctDistance | PointsDistance | AtrDistance, Field(discriminator="type")]
TargetDistance = Annotated[
    PctDistance | PointsDistance | AtrDistance | RiskRewardDistance,
    Field(discriminator="type"),
]


class BarsTimeExit(SpecModel):
    """Exit after the position has been held for N bars."""

    type: Literal["bars"]
    bars: int = Field(ge=1, le=100_000, strict=True)


TimeExit = Annotated[BarsTimeExit, Field(discriminator="type")]


class EntryRules(SpecModel):
    """Signal conditions that open a position. At least one side is required."""

    long: Condition | None = None
    short: Condition | None = None

    @model_validator(mode="after")
    def _at_least_one_side(self) -> EntryRules:
        if self.long is None and self.short is None:
            raise ValueError("entry needs at least one of 'long' or 'short'")
        return self


class ExitRules(SpecModel):
    """Signal exits per side plus built-in exits. Whichever triggers first closes the trade."""

    long: Condition | None = None
    short: Condition | None = None
    stop_loss: StopDistance | None = None
    target: TargetDistance | None = None
    trailing_stop: StopDistance | None = None
    time_exit: TimeExit | None = None
    square_off_time: ClockTime | None = Field(
        default=None,
        description="Intraday only: close all open positions at this time (IST, HH:MM)",
    )

    @model_validator(mode="after")
    def _target_needs_stop(self) -> ExitRules:
        if isinstance(self.target, RiskRewardDistance) and self.stop_loss is None:
            raise ValueError("a 'risk_reward' target needs a 'stop_loss' to measure risk from")
        return self
