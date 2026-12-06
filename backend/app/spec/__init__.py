"""Strategy spec: the single source of truth for what a strategy does."""

from app.spec.base import SPEC_VERSION
from app.spec.errors import format_errors
from app.spec.indicators import INDICATORS, IndicatorDef, ParamDef
from app.spec.strategy import Metadata, StrategySpec, dump_strategy, parse_strategy

__all__ = [
    "INDICATORS",
    "SPEC_VERSION",
    "IndicatorDef",
    "Metadata",
    "ParamDef",
    "StrategySpec",
    "dump_strategy",
    "format_errors",
    "parse_strategy",
]
