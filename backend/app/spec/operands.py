"""Operands: the values that conditions compare."""

from typing import Annotated, Literal

from pydantic import Field

from app.spec.base import MAX_OFFSET, PriceField, SpecModel
from app.spec.indicators import IndicatorOperand


class PriceOperand(SpecModel):
    """A raw bar field, e.g. the close N bars ago."""

    type: Literal["price"]
    field: PriceField
    offset: int = Field(default=0, ge=0, le=MAX_OFFSET, description="Use the value N bars ago")


class ConstantOperand(SpecModel):
    """A fixed number, e.g. 30 for an RSI threshold."""

    type: Literal["constant"]
    value: float = Field(allow_inf_nan=False)


Operand = Annotated[
    PriceOperand | ConstantOperand | IndicatorOperand,
    Field(discriminator="type"),
]
