"""Top-level strategy spec and cross-field validation."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.spec.backtest import BacktestSettings
from app.spec.base import (
    MARKET_CLOSE,
    TIMEFRAME_MINUTES,
    SpecModel,
    Timeframe,
    is_intraday,
)
from app.spec.conditions import (
    MAX_CONDITION_DEPTH,
    MAX_CONDITION_NODES,
    Compare,
    Condition,
    condition_depth,
    iter_conditions,
)
from app.spec.exits import EntryRules, ExitRules
from app.spec.indicators import INDICATORS
from app.spec.market import Session, Universe
from app.spec.operands import ConstantOperand, PriceOperand
from app.spec.sizing import FixedCapital, PositionSizing, RiskPercent


class Metadata(SpecModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
    version: int = Field(ge=1, strict=True, description="Strategy revision, bumped on each edit")
    created_by: str = Field(min_length=1, max_length=120, description="User id, or 'ai'")


class StrategySpec(SpecModel):
    """A complete, self-contained backtestable strategy."""

    spec_version: Literal["1.0"] = Field(description="Version of this spec format")
    metadata: Metadata
    universe: Universe
    timeframe: Timeframe
    entry: EntryRules
    exit: ExitRules
    sizing: PositionSizing
    session: Session | None = Field(
        default=None, description="Intraday session rules; not allowed with the 1d timeframe"
    )
    backtest: BacktestSettings

    def conditions(self) -> Iterator[tuple[str, Condition]]:
        """(location, root condition) for every condition tree in the spec."""
        for loc, cond in (
            ("entry.long", self.entry.long),
            ("entry.short", self.entry.short),
            ("exit.long", self.exit.long),
            ("exit.short", self.exit.short),
        ):
            if cond is not None:
                yield loc, cond

    def indicator_operands(self) -> Iterator[tuple[str, BaseModel]]:
        for loc, root in self.conditions():
            for node in iter_conditions(root):
                if isinstance(node, Compare):
                    for operand in (node.left, node.right):
                        if not isinstance(operand, PriceOperand | ConstantOperand):
                            yield loc, operand

    @model_validator(mode="after")
    def _cross_checks(self) -> StrategySpec:
        errors: list[str] = []
        intraday_tf = is_intraday(self.timeframe)
        segment = self.universe.segment

        # Segment vs timeframe / square-off / shorting.
        if segment == "equity_intraday":
            if not intraday_tf:
                errors.append("segment 'equity_intraday' needs an intraday timeframe, not '1d'")
            if self.exit.square_off_time is None:
                errors.append(
                    "segment 'equity_intraday' requires exit.square_off_time, e.g. '15:15'"
                )
        else:
            if self.entry.short is not None:
                errors.append(
                    "short entries are only allowed in segment 'equity_intraday' "
                    "(delivery equity cannot be shorted)"
                )
            if self.exit.square_off_time is not None:
                errors.append("exit.square_off_time is only allowed in segment 'equity_intraday'")

        # Session rules only make sense intraday.
        if self.session is not None and not intraday_tf:
            errors.append("session rules are only allowed with intraday timeframes, not '1d'")
        sq = self.exit.square_off_time
        if sq is not None:
            window = self.session.trading_window if self.session else None
            start = window.start if window else "09:15"
            end = window.end if window else MARKET_CLOSE
            if not (start < sq <= end):
                errors.append(
                    f"exit.square_off_time {sq} must be after {start} and no later than {end}"
                )

        # Exit signals for a side that never enters.
        for side in ("long", "short"):
            if getattr(self.exit, side) is not None and getattr(self.entry, side) is None:
                errors.append(f"exit.{side} is set but there is no entry.{side}")

        # Sizing dependencies.
        if isinstance(self.sizing, RiskPercent) and self.exit.stop_loss is None:
            errors.append("sizing 'risk_percent' needs exit.stop_loss to compute position size")
        if (
            isinstance(self.sizing, FixedCapital)
            and self.sizing.amount > self.backtest.initial_capital
        ):
            errors.append(
                f"sizing amount {self.sizing.amount} exceeds initial_capital "
                f"{self.backtest.initial_capital}"
            )

        # Condition tree size.
        for loc, root in self.conditions():
            depth = condition_depth(root)
            if depth > MAX_CONDITION_DEPTH:
                errors.append(f"{loc} is nested {depth} levels deep; max is {MAX_CONDITION_DEPTH}")
            nodes = len(iter_conditions(root))
            if nodes > MAX_CONDITION_NODES:
                errors.append(f"{loc} has {nodes} nodes; max is {MAX_CONDITION_NODES}")

        # Indicator vs timeframe.
        tf_minutes = TIMEFRAME_MINUTES[self.timeframe]
        for loc, operand in self.indicator_operands():
            ind: str = operand.ind  # type: ignore[attr-defined]
            if INDICATORS[ind].intraday_only and not intraday_tf:
                errors.append(f"{loc}: {ind} needs an intraday timeframe, not '{self.timeframe}'")
            if ind == "OPENING_RANGE" and intraday_tf:
                minutes: int = operand.params.minutes  # type: ignore[attr-defined]
                if minutes % tf_minutes:
                    errors.append(
                        f"{loc}: OPENING_RANGE minutes ({minutes}) must be a multiple of the "
                        f"timeframe ({tf_minutes} min)"
                    )

        if errors:
            raise ValueError("; ".join(dict.fromkeys(errors)))
        return self


def parse_strategy(data: dict[str, Any] | str | bytes) -> StrategySpec:
    """Validate a spec from a dict or a JSON string. Raises pydantic.ValidationError."""
    if isinstance(data, dict):
        return StrategySpec.model_validate(data)
    return StrategySpec.model_validate_json(data)


def dump_strategy(spec: StrategySpec) -> dict[str, Any]:
    """JSON-compatible dict containing exactly the fields the spec was given."""
    return spec.model_dump(mode="json", exclude_unset=True)
