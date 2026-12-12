"""Turning an optimisation request into periods and trials (pure; the API stores the result)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app.engine.compiler import CompileError, compile_strategy
from app.optimise.evaluate import Objective
from app.optimise.space import Assignment, ParamRange, assign, check_ranges, grid
from app.optimise.windows import Period, Window, holdout_split, walk_forward_windows
from app.spec import format_errors, parse_strategy


class WalkForward(BaseModel):
    windows: int = Field(default=4, ge=1, le=12)
    in_sample_percent: float = Field(default=75, gt=0, lt=100)
    anchored: bool = False


class OptimiseRequest(BaseModel):
    ranges: list[ParamRange] = Field(min_length=1, max_length=4)
    objective: Objective = "sharpe"
    fill_mode: Literal["next_open", "signal_close"] = "next_open"
    holdout_percent: float = Field(default=0, ge=0, le=50)
    walk_forward: WalkForward | None = None


class PlanError(ValueError):
    pass


@dataclass
class Plan:
    optimise: Period  # everything optimisation may see (before the holdout)
    holdout: Period | None
    windows: list[Window]
    combos: list[Assignment]
    trials: list[tuple[int, Assignment, Period]]  # (window or -1, values, period)
    skipped: list[str] = field(default_factory=list)

    def periods(self) -> dict[str, Any]:
        return {
            "optimise": self.optimise.as_dict(),
            "holdout": self.holdout.as_dict() if self.holdout else None,
            "windows": [
                {
                    "index": w.index,
                    "in_sample": w.in_sample.as_dict(),
                    "out_of_sample": w.out_of_sample.as_dict(),
                }
                for w in self.windows
            ],
        }


def make_plan(spec: dict[str, Any], req: OptimiseRequest, max_trials: int) -> Plan:
    problems = check_ranges(spec, req.ranges)
    if problems:
        raise PlanError("; ".join(problems))
    bt = spec["backtest"]
    full = Period(dt.date.fromisoformat(bt["start_date"]), dt.date.fromisoformat(bt["end_date"]))
    try:
        optimise, holdout = holdout_split(full, req.holdout_percent)
        windows = (
            walk_forward_windows(
                optimise,
                req.walk_forward.windows,
                req.walk_forward.in_sample_percent,
                req.walk_forward.anchored,
            )
            if req.walk_forward
            else []
        )
    except ValueError as exc:
        raise PlanError(str(exc)) from exc

    combos: list[Assignment] = []
    skipped: list[str] = []
    for values in grid(req.ranges):
        try:
            compile_strategy(parse_strategy(assign(spec, req.ranges, values)))
            combos.append(values)
        except ValidationError as exc:
            skipped.append(f"{list(values)}: {format_errors(exc)[0]}")
        except CompileError as exc:
            skipped.append(f"{list(values)}: {exc}")
    if not combos:
        raise PlanError("no valid combination: " + (skipped[0] if skipped else "empty grid"))

    periods = [(w.index, w.in_sample) for w in windows] or [(-1, optimise)]
    trials = [(i, values, period) for i, period in periods for values in combos]
    if len(trials) > max_trials:
        raise PlanError(
            f"{len(combos)} combinations x {len(periods)} period(s) = {len(trials)} backtests; "
            f"the limit is {max_trials}. Use fewer values or windows."
        )
    return Plan(optimise, holdout, windows, combos, trials, skipped)
