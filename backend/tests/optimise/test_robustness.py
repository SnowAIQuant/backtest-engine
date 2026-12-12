from __future__ import annotations

from app.optimise.robustness import Point, best_point, grid_warnings, walk_forward_warnings


def surface(values: list[list[float]], trades: int = 100) -> list[Point]:
    return [Point((i, j), v, trades) for i, row in enumerate(values) for j, v in enumerate(row)]


def codes(points: list[Point], **kw: object) -> set[str]:
    shape = (5, 5)
    return {w.code for w in grid_warnings(points, shape, 30, "Sharpe", **kw)}  # type: ignore[arg-type]


PLATEAU = [
    [0.2, 0.3, 0.3, 0.2, 0.1],
    [0.3, 0.8, 0.9, 0.8, 0.2],
    [0.3, 0.9, 1.0, 0.9, 0.3],
    [0.2, 0.8, 0.9, 0.8, 0.2],
    [0.1, 0.2, 0.3, 0.2, 0.1],
]
SPIKE = [
    [0.2, 0.3, 0.3, 0.2, 0.1],
    [0.3, 0.1, 0.2, 0.1, 0.2],
    [0.3, 0.2, 2.0, 0.1, 0.3],
    [0.2, 0.1, 0.2, 0.2, 0.2],
    [0.1, 0.2, 0.3, 0.2, 0.1],
]


def test_plateau_is_fine_spike_is_flagged() -> None:
    assert codes(surface(PLATEAU)) == set()
    assert "isolated_peak" in codes(surface(SPIKE))


def test_low_trades() -> None:
    assert "low_trades" in codes(surface(PLATEAU, trades=12))


def test_edge_and_failures() -> None:
    edge = [row[:] for row in PLATEAU]
    edge[0][0] = 1.5
    assert {"edge", "isolated_peak"} <= codes(surface(edge))
    assert "failed_trials" in codes(surface(PLATEAU), failed=3)


def test_undefined_objectives() -> None:
    points = [Point((0, 0), None, 0), Point((0, 1), 0.5, 40)]
    assert best_point(points) == points[1]
    assert codes([Point((0, 0), None, 0)]) == {"no_valid"}


def test_walk_forward_warnings() -> None:
    w = walk_forward_warnings(
        [1.5, 1.2, 1.4], [0.2, -0.1, 0.3], 12, 30, [(0, 0), (4, 4), (0, 1)], (5, 5), 1
    )
    assert {x.code for x in w} == {"low_trades", "oos_decay", "unstable", "isolated_peak"}
    good = walk_forward_warnings([1.0, 1.1], [0.9, 0.8], 80, 30, [(2, 2), (2, 3)], (5, 5), 0)
    assert good == []
