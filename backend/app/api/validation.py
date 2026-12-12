"""Full spec validation for the UI: schema, compiler, charges profile and instruments.

Every problem has a JSON path into the spec (keys and list indices) and a message.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.data.repository import get_instrument
from app.engine.charges import load_profiles
from app.engine.compiler import CompileError, compile_strategy
from app.spec import StrategySpec, error_items, parse_strategy

Path = list[str | int]


@dataclass
class Report:
    spec: StrategySpec | None = None
    errors: list[tuple[Path, str]] = field(default_factory=list)
    warnings: list[tuple[Path, str]] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.errors


_INDEX = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


def parse_location(location: str) -> Path:
    """'entry.long.conditions[0].left' -> ['entry', 'long', 'conditions', 0, 'left']."""
    return [int(i) if i else key for key, i in _INDEX.findall(location)]


def format_location(path: Path) -> str:
    """['entry', 'long', 'conditions', 0] -> 'entry.long.conditions[0]' (inverse of the above)."""
    out = ""
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else part)
    return out


def _split(problem: str) -> tuple[Path, str]:
    where, sep, message = problem.partition(": ")
    if not sep or " " in where:
        return [], problem
    return parse_location(where), message


def validate_spec(raw: Any, session: Session | None = None) -> Report:
    report = Report()
    if not isinstance(raw, dict):
        report.errors.append(([], "the spec must be a JSON object"))
        return report
    try:
        spec = parse_strategy(raw)
    except ValidationError as exc:
        report.errors.extend(error_items(exc))
        return report
    try:
        compiled = compile_strategy(spec)
        report.warnings.extend(_split(w) for w in compiled.warnings)
    except CompileError as exc:
        report.errors.extend(_split(p) for p in exc.problems)
    profiles = load_profiles()
    name = spec.backtest.charges_profile
    if name not in profiles:
        known = ", ".join(sorted(profiles))
        report.errors.append(
            (["backtest", "charges_profile"], f"unknown charges profile {name!r}; known: {known}")
        )
    elif profiles[name].segment not in ("any", spec.universe.segment):
        report.warnings.append(
            (
                ["backtest", "charges_profile"],
                f"profile {name!r} is for {profiles[name].segment}, "
                f"but the strategy trades {spec.universe.segment}",
            )
        )
    if session is not None:
        for i, inst in enumerate(spec.universe.instruments):
            try:
                get_instrument(session, inst.exchange, inst.symbol)
            except LookupError:
                report.errors.append(
                    (
                        ["universe", "instruments", i],
                        f"{inst.exchange}:{inst.symbol} isn't in Kite's list of stocks and indices",
                    )
                )
    report.spec = spec if report.valid else None
    return report
