"""Condition trees: logical groups (all / any / not) over leaf comparisons."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.spec.base import SpecModel
from app.spec.operands import ConstantOperand, Operand

ComparisonOp = Literal["gt", "gte", "lt", "lte", "eq", "crosses_above", "crosses_below"]


class Compare(SpecModel):
    """Leaf comparison ``left <op> right``, evaluated on the current bar.

    ``crosses_above``: left[t-1] <= right[t-1] and left[t] > right[t].
    ``crosses_below``: left[t-1] >= right[t-1] and left[t] < right[t].
    """

    type: Literal["compare"]
    left: Operand
    op: ComparisonOp
    right: Operand

    @model_validator(mode="after")
    def _not_two_constants(self) -> Compare:
        if isinstance(self.left, ConstantOperand) and isinstance(self.right, ConstantOperand):
            raise ValueError(
                "a comparison between two constants is always true or always false; "
                "at least one side must be a price or indicator"
            )
        return self


class All(SpecModel):
    """True when every child condition is true (logical AND)."""

    type: Literal["all"]
    conditions: list[Condition] = Field(min_length=1)


class AnyOf(SpecModel):
    """True when at least one child condition is true (logical OR)."""

    type: Literal["any"]
    conditions: list[Condition] = Field(min_length=1)


class Not(SpecModel):
    """Negates its child condition."""

    type: Literal["not"]
    condition: Condition


Condition = Annotated[Compare | All | AnyOf | Not, Field(discriminator="type")]

All.model_rebuild()
AnyOf.model_rebuild()
Not.model_rebuild()

MAX_CONDITION_DEPTH = 8
MAX_CONDITION_NODES = 200


def condition_depth(c: Condition) -> int:
    if isinstance(c, Compare):
        return 1
    if isinstance(c, Not):
        return 1 + condition_depth(c.condition)
    return 1 + max(condition_depth(child) for child in c.conditions)


def iter_conditions(c: Condition) -> list[Condition]:
    """All nodes of the tree, depth-first, including ``c``."""
    out: list[Condition] = [c]
    if isinstance(c, Not):
        out += iter_conditions(c.condition)
    elif isinstance(c, All | AnyOf):
        for child in c.conditions:
            out += iter_conditions(child)
    return out
