"""Compile a validated ``StrategySpec`` into an executable plan.

The compiler

- walks every condition tree and the built-in exits, collecting the indicator instances
  needed, deduplicated by (indicator, params, source): ``EMA(20) on close`` used in entry and
  exit, at different offsets, is computed once; MACD's ``macd`` and ``signal`` outputs share
  one instance;
- assigns each needed series (a price field or an indicator output) a history buffer just
  deep enough for the largest offset used (+1 for crossings, which also read the previous
  bar);
- checks operands are comparable (same unit, constants in range, no self-comparison) and
  raises ``CompileError`` listing every problem with its location;
- computes the overall warm-up: bars until every operand of every rule can have a value;
- builds evaluator nodes; ``CompiledStrategy.new_state()`` returns fresh per-instrument state.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from app.engine.evaluator import (
    AllNode,
    AnyNode,
    CompareNode,
    ConstRef,
    IndicatorFeed,
    Node,
    NotNode,
    Ref,
    SeriesRef,
    StrategyState,
)
from app.engine.units import (
    DISCRETE_UNITS,
    UNIT_LABELS,
    Unit,
    constant_problem,
    indicator_unit,
    price_unit,
)
from app.indicators import Context, create, output_names
from app.spec.base import TIMEFRAME_MINUTES
from app.spec.conditions import All, AnyOf, Compare, Condition, Not
from app.spec.exits import AtrDistance
from app.spec.indicators import INDICATORS
from app.spec.operands import ConstantOperand, PriceOperand
from app.spec.strategy import StrategySpec

RULES = ("entry.long", "entry.short", "exit.long", "exit.short")
CROSSES = ("crosses_above", "crosses_below")


class CompileError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("strategy cannot be compiled:\n" + "\n".join(f"- {p}" for p in problems))


@dataclass(frozen=True)
class IndicatorKey:
    ind: str
    params: tuple[tuple[str, float], ...]
    source: str | None

    def label(self) -> str:
        args = [f"{k}={v:g}" for k, v in self.params]
        if self.source:
            args.append(f"source={self.source}")
        return f"{self.ind}({', '.join(args)})"


@dataclass(frozen=True)
class SeriesKey:
    """A price field (``ind`` is None) or one output of an indicator instance."""

    field: str | None = None
    ind: IndicatorKey | None = None
    output: str | None = None

    def label(self) -> str:
        if self.ind is None:
            return str(self.field)
        name = self.ind.label()
        return f"{name}.{self.output}" if self.output != "value" else name


@dataclass(frozen=True)
class CompiledStrategy:
    spec: StrategySpec
    context: Context
    indicators: tuple[IndicatorKey, ...]
    series: tuple[SeriesKey, ...]
    depths: tuple[int, ...]
    rules: dict[str, Node]
    named_series: dict[str, int]
    warmup_bars: int
    warnings: tuple[str, ...] = ()

    def new_state(self) -> StrategyState:
        """Fresh indicator objects and empty history for one instrument."""
        feeds = []
        for key in self.indicators:
            names = output_names(key.ind)
            targets = tuple(
                (names.index(str(s.output)), i) for i, s in enumerate(self.series) if s.ind == key
            )
            feeds.append(
                IndicatorFeed(create(key.ind, dict(key.params), key.source, self.context), targets)
            )
        prices = [(str(s.field), i) for i, s in enumerate(self.series) if s.ind is None]
        return StrategyState(feeds, prices, self.depths, self.rules, self.named_series)


@dataclass
class _Builder:
    series: dict[SeriesKey, int] = field(default_factory=dict)
    depths: list[int] = field(default_factory=list)
    warmups: list[int] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def series_index(self, key: SeriesKey, depth: int, warmup: int) -> int:
        if key not in self.series:
            self.series[key] = len(self.depths)
            self.depths.append(1)
        idx = self.series[key]
        self.depths[idx] = max(self.depths[idx], depth)
        self.warmups.append(warmup)
        return idx


def _indicator_key(operand: BaseModel) -> IndicatorKey:
    params: dict[str, Any] = operand.params.model_dump()  # type: ignore[attr-defined]
    return IndicatorKey(
        operand.ind,  # type: ignore[attr-defined]
        tuple(sorted((k, float(v)) for k, v in params.items())),
        getattr(operand, "source", None),
    )


@dataclass(frozen=True)
class _Resolved:
    ref: Ref
    unit: Unit | None  # None for constants
    label: str
    identity: tuple[Any, ...] | None  # (series, offset) to detect self-comparison


def _resolve(operand: Any, b: _Builder, extra: int) -> _Resolved:
    """Register the operand's series (with history depth for its offset; ``extra`` = 1 for
    crossings, which also read the previous bar) and return a reference to it."""
    if isinstance(operand, ConstantOperand):
        return _Resolved(ConstRef(operand.value), None, f"{operand.value:g}", None)
    offset: int = operand.offset
    ago = f" {offset} bar{'s' if offset != 1 else ''} ago" if offset else ""
    if isinstance(operand, PriceOperand):
        key = SeriesKey(field=operand.field)
        unit = price_unit(operand.field)
        warmup = 1
    else:
        ind_key = _indicator_key(operand)
        output = getattr(operand, "output", None) or "value"
        key = SeriesKey(ind=ind_key, output=output)
        unit = indicator_unit(ind_key.ind, output, ind_key.source)
        warmup = INDICATORS[ind_key.ind].warmup_bars(dict(ind_key.params))
    idx = b.series_index(key, depth=offset + extra + 1, warmup=warmup + offset + extra)
    return _Resolved(SeriesRef(idx, offset), unit, key.label() + ago, (key, offset))


def _compile_condition(cond: Condition, loc: str, b: _Builder) -> Node:
    if isinstance(cond, All):
        return AllNode(
            tuple(
                _compile_condition(c, f"{loc}.conditions[{i}]", b)
                for i, c in enumerate(cond.conditions)
            )
        )
    if isinstance(cond, AnyOf):
        return AnyNode(
            tuple(
                _compile_condition(c, f"{loc}.conditions[{i}]", b)
                for i, c in enumerate(cond.conditions)
            )
        )
    if isinstance(cond, Not):
        return NotNode(_compile_condition(cond.condition, f"{loc}.condition", b))
    assert isinstance(cond, Compare)
    extra = 1 if cond.op in CROSSES else 0
    left, right = _resolve(cond.left, b, extra), _resolve(cond.right, b, extra)
    _check_comparable(cond, loc, left, right, b)
    return CompareNode(left.ref, cond.op, right.ref)


def _check_comparable(
    cond: Compare, loc: str, left: _Resolved, right: _Resolved, b: _Builder
) -> None:
    where = f"{loc}: {left.label} {cond.op} {right.label}"
    if left.identity is not None and left.identity == right.identity:
        b.problems.append(f"{where}: compares a value with itself, so the result never changes")
        return
    if left.unit is not None and right.unit is not None and left.unit != right.unit:
        left_kind, right_kind = UNIT_LABELS[left.unit], UNIT_LABELS[right.unit]
        b.problems.append(f"{where}: cannot compare {left_kind} with {right_kind}")
        return
    for side, other in ((left, right), (right, left)):
        if side.unit is not None and isinstance(other.ref, ConstRef):
            problem = constant_problem(side.unit, other.ref.value)
            if problem:
                b.problems.append(f"{where}: {problem}")
    units = {u for u in (left.unit, right.unit) if u is not None}
    if cond.op == "eq" and not units & DISCRETE_UNITS:
        b.warnings.append(
            f"{where}: 'eq' on continuous values only matches exact equality and may never fire"
        )


def _exit_atrs(spec: StrategySpec) -> Iterator[tuple[str, AtrDistance]]:
    for name in ("stop_loss", "target", "trailing_stop"):
        distance = getattr(spec.exit, name)
        if isinstance(distance, AtrDistance):
            yield f"exit.{name}.atr", distance


def compile_strategy(spec: StrategySpec) -> CompiledStrategy:
    b = _Builder()
    rules: dict[str, Node] = {}
    for name in RULES:
        side, direction = name.split(".")
        cond = getattr(getattr(spec, side), direction)
        if cond is not None:
            rules[name] = _compile_condition(cond, name, b)

    named: dict[str, int] = {}
    for name, distance in _exit_atrs(spec):
        key = SeriesKey(
            ind=IndicatorKey("ATR", (("period", float(distance.period)),), None), output="value"
        )
        named[name] = b.series_index(key, depth=1, warmup=distance.period + 1)

    if b.problems:
        raise CompileError(b.problems)

    series = tuple(sorted(b.series, key=b.series.__getitem__))
    indicators = tuple(dict.fromkeys(s.ind for s in series if s.ind is not None))
    return CompiledStrategy(
        spec=spec,
        context=Context(timeframe_minutes=TIMEFRAME_MINUTES[spec.timeframe]),
        indicators=indicators,
        series=series,
        depths=tuple(b.depths),
        rules=rules,
        named_series=named,
        warmup_bars=max(b.warmups, default=1),
        warnings=tuple(b.warnings),
    )
