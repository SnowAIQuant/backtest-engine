import math

import pytest

from app.engine.logic import all_of, any_of, compare, holds, not_

NAN = math.nan


@pytest.mark.parametrize(
    ("op", "left", "right", "expected"),
    [
        ("gt", 2, 1, True),
        ("gte", 1, 1, True),
        ("lt", 2, 1, False),
        ("lte", 1, 1, True),
        ("eq", 1, 1, True),
        ("gt", NAN, 1, None),
        ("lt", 1, NAN, None),
    ],
)
def test_compare(op: str, left: float, right: float, expected: bool | None) -> None:
    assert compare(op, left, right) is expected  # type: ignore[arg-type]


def test_crosses_need_previous_values() -> None:
    assert compare("crosses_above", 11, 10, 9, 10) is True
    assert compare("crosses_above", 11, 10, 10, 10) is True  # touching then above counts
    assert compare("crosses_above", 11, 10, 11, 10) is False  # already above
    assert compare("crosses_above", 11, 10, NAN, 10) is None  # previous bar warming up
    assert compare("crosses_below", 9, 10, 10, 10) is True


def test_warmup_never_fires_even_under_not() -> None:
    warming = compare("lt", NAN, 30)
    assert not holds(warming)
    assert not holds(not_(warming))  # "not (RSI < 30)" must not fire during warm-up
    assert not holds(any_of([warming, False]))
    assert holds(any_of([warming, True]))
    assert not holds(all_of([warming, True]))
    assert all_of([warming, False]) is False
    assert holds(all_of([True, True]))
