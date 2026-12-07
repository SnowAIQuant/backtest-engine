"""Table-driven: each operator, offsets, nested groups and warm-up edges.

Expected rows use T / F / U (unknown: not enough history or indicator warming up).
Unknown never fires: ``fires`` must equal ``truth is True``.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.engine.logic import Truth
from tests.engine.helpers import Ind, K, P, all_, any_, closes, cmp, compiled, fires, not_, truths

T, F, U = True, False, None
SERIES = [1, 2, 3, 2, 2, 3]
BARS = closes(SERIES)


def check(condition: dict[str, Any], expected: list[Truth], bars: Any = BARS) -> None:
    c = compiled(condition)
    assert truths(c, bars) == expected
    assert fires(c, bars) == [e is True for e in expected]


OPERATORS = [
    # closes 1 2 3 2 2 3 against a constant
    ("gt", 2, [F, F, T, F, F, T]),
    ("gte", 2, [F, T, T, T, T, T]),
    ("lt", 2, [T, F, F, F, F, F]),
    ("lte", 2, [T, T, F, T, T, F]),
    ("eq", 2, [F, T, F, T, T, F]),
    ("crosses_above", 2.5, [U, F, T, F, F, T]),
    ("crosses_below", 2.5, [U, F, F, T, F, F]),
    # Touching the level: from <= to > is a cross above; from 2 to 2 is not a cross below.
    ("crosses_above", 2, [U, F, T, F, F, T]),
    ("crosses_below", 2, [U, F, F, F, F, F]),
]


@pytest.mark.parametrize(
    ("op", "level", "expected"), OPERATORS, ids=[f"{o}-{v}" for o, v, _ in OPERATORS]
)
def test_operator_against_constant(op: str, level: float, expected: list[Truth]) -> None:
    check(cmp(P(), op, K(level)), expected)


def test_constant_on_the_left_mirrors() -> None:
    check(cmp(K(2.5), "crosses_below", P()), [U, F, T, F, F, T])


OFFSETS = [
    ("rising close", cmp(P(), "gt", P(offset=1)), [U, T, T, F, F, T]),
    ("yesterday rose", cmp(P(offset=1), "gt", P(offset=2)), [U, U, T, T, F, F]),
    ("cross, one bar late", cmp(P(offset=1), "crosses_above", K(2.5)), [U, U, F, T, F, F]),
    ("other field", cmp(P("high", 2), "lt", K(2)), [U, U, T, F, F, F]),
    ("close crosses yesterday's close", cmp(P(), "crosses_above", P(offset=1)), [U, U, F, F, F, T]),
]


@pytest.mark.parametrize(("_name", "condition", "expected"), OFFSETS, ids=[o[0] for o in OFFSETS])
def test_offsets(_name: str, condition: dict[str, Any], expected: list[Truth]) -> None:
    check(condition, expected)


# A = close > 1.5 is known from bar 1; W = SMA(3) > 0 is unknown for bars 1-2.
A = cmp(P(), "gt", K(1.5))
W = cmp(Ind("SMA", period=3), "gt", K(0))
GROUPS = [
    ("all(A, W)", all_(A, W), [F, U, T, T, T, T]),
    ("any(A, W)", any_(A, W), [U, T, T, T, T, T]),
    ("not(W)", not_(W), [U, U, F, F, F, F]),
    ("not(all(A, W))", not_(all_(A, W)), [T, U, F, F, F, F]),
    ("any(not(A), W)", any_(not_(A), W), [T, U, T, T, T, T]),
    ("all(any(A, W), not(A))", all_(any_(A, W), not_(A)), [U, F, F, F, F, F]),
    ("deep", not_(not_(not_(all_(A, any_(W, A))))), [T, F, F, F, F, F]),
]


@pytest.mark.parametrize(("_name", "condition", "expected"), GROUPS, ids=[g[0] for g in GROUPS])
def test_nested_groups(_name: str, condition: dict[str, Any], expected: list[Truth]) -> None:
    check(condition, expected)


WARMUP = [
    ("SMA(3) defined from bar 3", cmp(Ind("SMA", period=3), "gt", K(0)), [U, U, T, T, T, T]),
    (
        "cross needs SMA on the previous bar too",
        cmp(P(), "crosses_above", Ind("SMA", period=3)),
        [U, U, U, F, F, T],
    ),
    ("SMA offset 2", cmp(Ind("SMA", offset=2, period=3), "gt", K(0)), [U, U, U, U, T, T]),
    (
        "RSI(3) never fires under not() while warming",
        not_(cmp(Ind("RSI", period=3), "lt", K(30))),
        [U, U, U, T, T, T],
    ),
]


@pytest.mark.parametrize(("_name", "condition", "expected"), WARMUP, ids=[w[0] for w in WARMUP])
def test_warmup_edges(_name: str, condition: dict[str, Any], expected: list[Truth]) -> None:
    check(condition, expected)
