"""Parameter ranges over a spec, and the grid of combinations they span.

A range varies one value of the spec, written at one or more JSON paths (the same RSI period
used in the entry and the exit is one parameter). Values are ``start, start+step, ... <= stop``.
"""

from __future__ import annotations

import copy
import itertools
import math
from typing import Any

from pydantic import BaseModel, Field, model_validator

Path = list[str | int]
Value = int | float
Assignment = tuple[Value, ...]  # one value per range, in range order

MAX_VALUES_PER_RANGE = 50


class ParamRange(BaseModel):
    label: str = Field(default="", max_length=120)
    paths: list[Path] = Field(min_length=1, max_length=20)
    start: float
    stop: float
    step: float = Field(gt=0)

    @model_validator(mode="after")
    def _order(self) -> ParamRange:
        if self.stop < self.start:
            raise ValueError("stop must be at least start")
        if self.count() > MAX_VALUES_PER_RANGE:
            raise ValueError(f"at most {MAX_VALUES_PER_RANGE} values per range")
        return self

    def count(self) -> int:
        return math.floor((self.stop - self.start) / self.step + 1e-9) + 1

    def is_integral(self) -> bool:
        return all(float(v).is_integer() for v in (self.start, self.stop, self.step))

    def values(self) -> list[Value]:
        out: list[Value] = []
        for i in range(self.count()):
            v = self.start + i * self.step
            out.append(round(v) if self.is_integral() else round(v, 10))
        return out


def get_at(data: Any, path: Path) -> Any:
    for part in path:
        if isinstance(part, int):
            if not isinstance(data, list) or not -len(data) <= part < len(data):
                raise KeyError(part)
        elif not isinstance(data, dict) or part not in data:
            raise KeyError(part)
        data = data[part]
    return data


def _set_at(data: Any, path: Path, value: Value) -> None:
    for part in path[:-1]:
        data = data[part]
    data[path[-1]] = value


def check_ranges(spec: dict[str, Any], ranges: list[ParamRange]) -> list[str]:
    """Problems with ``ranges`` against ``spec``: paths that aren't numbers, or a path used
    twice. (Values the spec rejects, like 2.5 for an integer period, are skipped per
    combination when the plan is made.)"""
    problems: list[str] = []
    seen: set[str] = set()
    for i, r in enumerate(ranges):
        name = r.label or f"range {i + 1}"
        for path in r.paths:
            key = repr(path)
            if key in seen:
                problems.append(f"{name}: {path} is varied by two ranges")
            seen.add(key)
            try:
                current = get_at(spec, path)
            except KeyError:
                problems.append(f"{name}: {path} is not in the spec")
                continue
            if isinstance(current, bool) or not isinstance(current, int | float):
                problems.append(f"{name}: {path} is not a number")
    return problems


def grid(ranges: list[ParamRange]) -> list[Assignment]:
    return list(itertools.product(*(r.values() for r in ranges)))


def grid_size(ranges: list[ParamRange]) -> int:
    return math.prod(r.count() for r in ranges)


def assign(spec: dict[str, Any], ranges: list[ParamRange], values: Assignment) -> dict[str, Any]:
    """A copy of ``spec`` with each range's value written at all its paths."""
    out = copy.deepcopy(spec)
    for r, v in zip(ranges, values, strict=True):
        written: Value = int(v) if float(v).is_integer() else float(v)
        for path in r.paths:
            get_at(out, path)  # must exist
            _set_at(out, path, written)
    return out


def grid_index(ranges: list[ParamRange], values: Assignment) -> tuple[int, ...]:
    """Position of ``values`` in the grid, one index per range."""
    return tuple(r.values().index(v) for r, v in zip(ranges, values, strict=True))
