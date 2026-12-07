"""Condition logic with warm-up handling.

A comparison involving a NaN (an indicator still warming up, or undefined) is *unknown*
(``None``), not false: otherwise ``not (RSI < 30)`` would be true during warm-up and fire
trades on missing data. Unknown propagates through the tree (Kleene three-valued logic):

- ``all``: false if any child is false, else unknown if any is unknown, else true;
- ``any``: true if any child is true, else unknown if any is unknown, else false;
- ``not``: unknown stays unknown.

A rule fires only when its root is exactly true (``holds``): unknown counts as false.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from app.spec.conditions import ComparisonOp

Truth = bool | None


def compare(
    op: ComparisonOp,
    left: float,
    right: float,
    prev_left: float = math.nan,
    prev_right: float = math.nan,
) -> Truth:
    """Evaluate one leaf comparison on the current bar (prev_* = previous bar's values)."""
    if math.isnan(left) or math.isnan(right):
        return None
    if op == "gt":
        return left > right
    if op == "gte":
        return left >= right
    if op == "lt":
        return left < right
    if op == "lte":
        return left <= right
    if op == "eq":
        return left == right
    if math.isnan(prev_left) or math.isnan(prev_right):
        return None
    if op == "crosses_above":
        return prev_left <= prev_right and left > right
    if op == "crosses_below":
        return prev_left >= prev_right and left < right
    raise ValueError(f"unknown comparison {op!r}")


def all_of(values: Iterable[Truth]) -> Truth:
    unknown = False
    for v in values:
        if v is False:
            return False
        unknown |= v is None
    return None if unknown else True


def any_of(values: Iterable[Truth]) -> Truth:
    unknown = False
    for v in values:
        if v is True:
            return True
        unknown |= v is None
    return None if unknown else False


def not_(value: Truth) -> Truth:
    return None if value is None else not value


def holds(value: Truth) -> bool:
    return value is True
