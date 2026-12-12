from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.optimise.space import ParamRange, assign, check_ranges, grid, grid_index
from tests.api.conftest import ema_spec

FAST = [["entry", "long", "left", "params", "period"], ["exit", "long", "left", "params", "period"]]
STOP = [["exit", "stop_loss", "percent"]]


def test_values() -> None:
    assert ParamRange(paths=FAST, start=10, stop=20, step=2).values() == [10, 12, 14, 16, 18, 20]
    assert ParamRange(paths=FAST, start=10, stop=19, step=4).values() == [10, 14, 18]
    assert ParamRange(paths=STOP, start=1, stop=2, step=0.25).values() == [1, 1.25, 1.5, 1.75, 2]
    assert ParamRange(paths=STOP, start=0.1, stop=0.3, step=0.1).values() == [0.1, 0.2, 0.3]


def test_bad_ranges() -> None:
    with pytest.raises(ValidationError, match="stop must be"):
        ParamRange(paths=FAST, start=5, stop=1, step=1)
    with pytest.raises(ValidationError, match="at most 50"):
        ParamRange(paths=FAST, start=1, stop=500, step=1)


def test_check_ranges() -> None:
    spec = ema_spec()
    assert check_ranges(spec, [ParamRange(paths=FAST, start=3, stop=9, step=2)]) == []
    problems = check_ranges(
        spec,
        [
            ParamRange(label="fast", paths=FAST, start=3, stop=4, step=0.5),
            ParamRange(paths=[["entry", "long", "op"]], start=1, stop=2, step=1),
            ParamRange(paths=[["nope", 0]], start=1, stop=2, step=1),
            ParamRange(paths=[FAST[0]], start=1, stop=2, step=1),
        ],
    )
    assert any("is not a number" in p for p in problems)
    assert any("is not in the spec" in p for p in problems)
    assert any("two ranges" in p for p in problems)


def test_assign_writes_every_path_and_keeps_types() -> None:
    ranges = [
        ParamRange(paths=FAST, start=3, stop=5, step=2),
        ParamRange(paths=STOP, start=1, stop=2, step=1),
    ]
    combos = grid(ranges)
    assert combos == [(3, 1), (3, 2), (5, 1), (5, 2)]
    out = assign(ema_spec(), ranges, combos[3])
    assert out["entry"]["long"]["left"]["params"]["period"] == 5
    assert out["exit"]["long"]["left"]["params"]["period"] == 5
    assert isinstance(out["entry"]["long"]["left"]["params"]["period"], int)
    assert out["exit"]["stop_loss"]["percent"] == 2
    halves = [ParamRange(paths=STOP, start=1, stop=2, step=0.5)]
    assert assign(ema_spec(), halves, (1.5,))["exit"]["stop_loss"]["percent"] == 1.5
    assert ema_spec()["entry"]["long"]["left"]["params"]["period"] == 5  # input not changed
    assert grid_index(ranges, (5, 1)) == (1, 0)
