"""StrategyRunner: one compiled strategy, one evaluator state per instrument."""

from __future__ import annotations

import math

from app.data.types import Bar
from app.engine.compiler import CompiledStrategy
from app.engine.evaluator import StrategyState


class StrategyRunner:
    def __init__(self, compiled: CompiledStrategy, instruments: list[str]) -> None:
        self.compiled = compiled
        self.states: dict[str, StrategyState] = {i: compiled.new_state() for i in instruments}

    def on_bar(self, bar: Bar) -> None:
        self.states[bar.instrument].update(bar)

    def fires(self, instrument: str, rule: str) -> bool:
        return self.states[instrument].evaluate(rule)

    def exit_atr(self, instrument: str) -> float:
        """ATR used by ATR-based exits on the current bar (NaN if none or not warmed up)."""
        state = self.states[instrument]
        for name in ("exit.stop_loss.atr", "exit.target.atr", "exit.trailing_stop.atr"):
            if name in state.named_series:
                return state.value(name)
        return math.nan

    def exit_atr_for(self, instrument: str, rule: str) -> float:
        state = self.states[instrument]
        name = f"exit.{rule}.atr"
        return state.value(name) if name in state.named_series else math.nan
