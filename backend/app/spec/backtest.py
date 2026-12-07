"""Backtest run settings."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.spec.base import SpecModel


class PctSlippage(SpecModel):
    """Fill price moves against the trade by this percentage (0.05 means 0.05%)."""

    type: Literal["pct"]
    percent: float = Field(ge=0, le=5)


class TicksSlippage(SpecModel):
    """Fill price moves against the trade by N ticks of the instrument's tick size."""

    type: Literal["ticks"]
    ticks: int = Field(ge=0, le=1000, strict=True)


Slippage = Annotated[PctSlippage | TicksSlippage, Field(discriminator="type")]


class BacktestSettings(SpecModel):
    start_date: dt.date
    end_date: dt.date
    initial_capital: float = Field(gt=0, description="INR")
    slippage: Slippage
    charges_profile: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,64}$")] = Field(
        description="Name of a charges profile in the fees config, e.g. 'zerodha_equity_delivery'"
    )

    @model_validator(mode="after")
    def _date_order(self) -> BacktestSettings:
        if self.start_date >= self.end_date:
            raise ValueError(
                f"start_date {self.start_date} must be before end_date {self.end_date}"
            )
        return self
