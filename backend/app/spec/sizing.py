"""Position sizing: how many shares each entry buys or sells."""

from typing import Annotated, Literal

from pydantic import Field

from app.spec.base import SpecModel


class FixedQuantity(SpecModel):
    """Always trade this many shares."""

    type: Literal["fixed_quantity"]
    quantity: int = Field(ge=1, strict=True)


class FixedCapital(SpecModel):
    """Deploy this much capital (INR) per trade; quantity = floor(amount / entry price)."""

    type: Literal["fixed_capital"]
    amount: float = Field(gt=0)


class PercentEquity(SpecModel):
    """Deploy this percentage of current equity per trade."""

    type: Literal["percent_equity"]
    percent: float = Field(gt=0, le=100)


class RiskPercent(SpecModel):
    """Risk this percentage of equity per trade: quantity = risk amount / stop distance.

    Requires ``exit.stop_loss``.
    """

    type: Literal["risk_percent"]
    percent: float = Field(gt=0, le=100)


PositionSizing = Annotated[
    FixedQuantity | FixedCapital | PercentEquity | RiskPercent,
    Field(discriminator="type"),
]
