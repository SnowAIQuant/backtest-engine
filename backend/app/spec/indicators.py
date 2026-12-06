"""Registry of allowed indicators and the operand models generated from it.

Each registry entry declares the indicator's parameters (type, bounds), its named outputs
(for multi-output indicators such as MACD) and whether it reads a price ``source``.
From that, one Pydantic model per indicator is generated, and they are combined into a
union discriminated on ``ind``. This gives precise per-indicator JSON Schema (useful for
the node editor and for LLM structured output) and precise validation errors.

Parameters are always explicit in a spec: the registry ``default`` is a UI/LLM suggestion,
not something filled in silently.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal, Union

from pydantic import BaseModel, Field, create_model, model_validator

from app.spec.base import MAX_OFFSET, PriceField, SpecModel


@dataclass(frozen=True)
class ParamDef:
    kind: type[int] | type[float]
    default: int | float
    ge: int | float
    le: int | float
    description: str = ""


@dataclass(frozen=True)
class IndicatorDef:
    name: str
    description: str
    params: Mapping[str, ParamDef]
    outputs: tuple[str, ...] = ()
    """Named outputs. Empty means a single unnamed output (no ``output`` field)."""
    uses_source: bool = True
    """Whether the indicator reads a single price series given by ``source``."""
    intraday_only: bool = False
    check: Callable[[Mapping[str, Any]], None] | None = field(default=None, compare=False)
    """Cross-parameter check; raise ValueError with a clear message on failure."""


def _period(default: int, description: str = "Lookback length in bars") -> ParamDef:
    return ParamDef(int, default, 1, 500, description)


def _macd_check(p: Mapping[str, Any]) -> None:
    if p["fast"] >= p["slow"]:
        raise ValueError(f"MACD 'fast' ({p['fast']}) must be less than 'slow' ({p['slow']})")


_DEFS: tuple[IndicatorDef, ...] = (
    IndicatorDef("SMA", "Simple moving average", {"period": _period(20)}),
    IndicatorDef("EMA", "Exponential moving average", {"period": _period(20)}),
    IndicatorDef("WMA", "Weighted moving average", {"period": _period(20)}),
    IndicatorDef("RSI", "Relative strength index (Wilder), 0-100", {"period": _period(14)}),
    IndicatorDef(
        "MACD",
        "Moving average convergence/divergence",
        {
            "fast": _period(12, "Fast EMA length"),
            "slow": _period(26, "Slow EMA length"),
            "signal": _period(9, "Signal EMA length"),
        },
        outputs=("macd", "signal", "histogram"),
        check=_macd_check,
    ),
    IndicatorDef(
        "BBANDS",
        "Bollinger Bands",
        {
            "period": _period(20),
            "std_dev": ParamDef(float, 2.0, 0.1, 10.0, "Band width in standard deviations"),
        },
        outputs=("upper", "middle", "lower"),
    ),
    IndicatorDef("ATR", "Average true range (Wilder)", {"period": _period(14)}, uses_source=False),
    IndicatorDef(
        "SUPERTREND",
        "Supertrend. 'direction' is +1 in an uptrend and -1 in a downtrend",
        {
            "period": _period(10, "ATR length"),
            "multiplier": ParamDef(float, 3.0, 0.1, 20.0, "ATR multiplier"),
        },
        outputs=("value", "direction"),
        uses_source=False,
    ),
    IndicatorDef(
        "STOCH",
        "Stochastic oscillator, 0-100",
        {
            "k_period": _period(14, "%K lookback"),
            "k_smooth": _period(3, "%K smoothing"),
            "d_period": _period(3, "%D smoothing"),
        },
        outputs=("k", "d"),
        uses_source=False,
    ),
    IndicatorDef(
        "ADX", "Average directional index, 0-100", {"period": _period(14)}, uses_source=False
    ),
    IndicatorDef(
        "VWAP",
        "Volume-weighted average price, reset each session",
        {},
        uses_source=False,
        intraday_only=True,
    ),
    IndicatorDef(
        "OPENING_RANGE",
        "High/low of the first N minutes of the session; undefined until the range completes",
        {"minutes": ParamDef(int, 15, 1, 375, "Range length in minutes from 09:15")},
        outputs=("high", "low"),
        uses_source=False,
        intraday_only=True,
    ),
)

INDICATORS: Mapping[str, IndicatorDef] = {d.name: d for d in _DEFS}


class _ParamsBase(SpecModel):
    """Base for generated ``<IND>Params`` models; runs the indicator's cross-parameter check."""

    indicator: ClassVar[str] = ""

    @model_validator(mode="after")
    def _cross_check(self) -> "_ParamsBase":
        check = INDICATORS[self.indicator].check
        if check is not None:
            check(self.model_dump())
        return self


def _params_model(d: IndicatorDef) -> type[BaseModel]:
    fields: dict[str, Any] = {}
    for pname, p in d.params.items():
        fields[pname] = (
            p.kind,
            Field(
                ge=p.ge,
                le=p.le,
                description=p.description or None,
                json_schema_extra={"examples": [p.default]},
                strict=p.kind is int,  # reject 14.0 / "14" / true for integer params
            ),
        )
    model = create_model(f"{d.name}Params", __base__=_ParamsBase, **fields)
    model.indicator = d.name
    return model


def _operand_model(d: IndicatorDef) -> type[BaseModel]:
    fields: dict[str, Any] = {
        "type": (Literal["indicator"], ...),
        "ind": (Literal[d.name], ...),
        "params": (_params_model(d), ...),
    }
    if d.uses_source:
        fields["source"] = (PriceField, Field(description="Price series the indicator reads"))
    if d.outputs:
        fields["output"] = (Literal[d.outputs], Field(description="Which output to use"))
    fields["offset"] = (
        int,
        Field(default=0, ge=0, le=MAX_OFFSET, description="Use the value N bars ago"),
    )
    return create_model(f"{d.name}Operand", __base__=SpecModel, __doc__=d.description, **fields)


INDICATOR_OPERAND_MODELS: tuple[type[BaseModel], ...] = tuple(_operand_model(d) for d in _DEFS)

if TYPE_CHECKING:
    IndicatorOperand = BaseModel
else:
    IndicatorOperand = Annotated[
        Union[INDICATOR_OPERAND_MODELS],  # noqa: UP007 - built at runtime
        Field(discriminator="ind"),
    ]
