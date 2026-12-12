"""Warnings that a "best" result may not be real: too few trades, a lone spike in the
parameter grid, a best value on the edge of the grid, and walk-forward results that fall
apart out of sample."""

from __future__ import annotations

import itertools
import statistics
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Flag:
    code: Literal[
        "low_trades", "isolated_peak", "edge", "failed_trials", "oos_decay", "unstable", "no_valid"
    ]
    severity: Literal["warning", "info"]
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "severity": self.severity, "message": self.message}


@dataclass(frozen=True)
class Point:
    index: tuple[int, ...]  # position in the grid, one index per range
    objective: float | None
    trades: int


def best_point(points: list[Point]) -> Point | None:
    valid = [p for p in points if p.objective is not None]
    return max(valid, key=lambda p: (p.objective, p.trades)) if valid else None


def neighbours(points: list[Point], center: Point) -> list[Point]:
    """Grid points one step away in any direction (including diagonals)."""
    by_index = {p.index: p for p in points}
    out = []
    for delta in itertools.product((-1, 0, 1), repeat=len(center.index)):
        if any(delta):
            idx = tuple(i + d for i, d in zip(center.index, delta, strict=True))
            if idx in by_index:
                out.append(by_index[idx])
    return out


def is_isolated_peak(points: list[Point], best: Point) -> tuple[bool, float | None]:
    """True when the neighbours' median is more than one standard deviation (of all valid
    results) below the best: a lone spike rather than a plateau. Also returns that median."""
    valid = [p.objective for p in points if p.objective is not None]
    near = [p.objective for p in neighbours(points, best) if p.objective is not None]
    if len(valid) < 3 or not near or best.objective is None:
        return False, None
    spread = statistics.pstdev(valid)
    median = statistics.median(near)
    return spread > 0 and best.objective - median > spread, median


def grid_warnings(
    points: list[Point],
    shape: tuple[int, ...],
    min_trades: int,
    objective_label: str,
    failed: int = 0,
) -> list[Flag]:
    out: list[Flag] = []
    best = best_point(points)
    if best is None:
        return [Flag("no_valid", "warning", "No combination produced a usable result.")]
    if best.trades < min_trades:
        out.append(
            Flag(
                "low_trades",
                "warning",
                f"The best combination made only {best.trades} trade"
                f"{'' if best.trades == 1 else 's'} (fewer than {min_trades}); "
                "too few to tell skill from luck.",
            )
        )
    isolated, median = is_isolated_peak(points, best)
    if isolated and median is not None and best.objective is not None:
        out.append(
            Flag(
                "isolated_peak",
                "warning",
                f"The best {objective_label} ({best.objective:.2f}) is an isolated peak: its "
                f"neighbours' median is {median:.2f}. Small changes to the parameters lose most "
                "of the edge, so it is likely fitted to noise. Prefer a value on a plateau.",
            )
        )
    edges = [
        i
        for i, (pos, n) in enumerate(zip(best.index, shape, strict=True))
        if n > 2 and pos in (0, n - 1)
    ]
    if edges:
        out.append(
            Flag(
                "edge",
                "info",
                "The best value is at the edge of the range for "
                f"{len(edges)} parameter{'' if len(edges) == 1 else 's'}; the optimum may lie "
                "outside it.",
            )
        )
    if failed:
        out.append(
            Flag("failed_trials", "info", f"{failed} combination(s) failed and were skipped.")
        )
    return out


def walk_forward_warnings(
    is_objectives: list[float | None],
    oos_objectives: list[float | None],
    oos_trades: int,
    min_trades: int,
    chosen: list[tuple[int, ...]],
    shape: tuple[int, ...],
    isolated_windows: int,
) -> list[Flag]:
    out: list[Flag] = []
    if oos_trades < min_trades:
        out.append(
            Flag(
                "low_trades",
                "warning",
                f"Only {oos_trades} out-of-sample trades in total (fewer than {min_trades}); "
                "the out-of-sample result can't be trusted yet.",
            )
        )
    ins = [v for v in is_objectives if v is not None]
    outs = [v for v in oos_objectives if v is not None]
    if ins and outs:
        mean_is, mean_oos = statistics.fmean(ins), statistics.fmean(outs)
        if mean_is > 0 and mean_oos < 0.5 * mean_is:
            out.append(
                Flag(
                    "oos_decay",
                    "warning",
                    f"Out of sample the objective averages {mean_oos:.2f} against {mean_is:.2f} "
                    "in sample (less than half): the optimised parameters don't carry forward.",
                )
            )
    for dim, n in enumerate(shape):
        if n > 2 and len(chosen) > 1:
            picks = [c[dim] for c in chosen]
            if max(picks) - min(picks) > (n - 1) / 2:
                out.append(
                    Flag(
                        "unstable",
                        "info",
                        "The best value of a parameter jumps across more than half its range "
                        "between windows; the optimum isn't stable.",
                    )
                )
                break
    if isolated_windows:
        out.append(
            Flag(
                "isolated_peak",
                "warning",
                f"In {isolated_windows} of {len(chosen)} windows the in-sample best was an "
                "isolated peak.",
            )
        )
    return out
