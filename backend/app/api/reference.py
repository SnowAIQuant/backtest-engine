"""Reference data for building the UI: the spec schema, indicators, charges profiles and
instruments."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.api.schemas import (
    ChargesProfileOut,
    IndicatorOut,
    ParamOut,
)
from app.engine.charges import all_profiles
from app.spec.indicators import INDICATORS
from app.spec.schema import build_schema

router = APIRouter(tags=["reference"])


@router.get("/spec/schema")
def spec_schema() -> dict[str, Any]:
    """JSON Schema of the strategy spec, with the indicator registry as x-indicator-registry."""
    return build_schema()


@router.get("/indicators")
def indicators() -> list[IndicatorOut]:
    return [
        IndicatorOut(
            name=name,
            description=d.description,
            params={
                p: ParamOut(type=pd.kind.__name__, default=pd.default, min=pd.ge, max=pd.le)
                for p, pd in d.params.items()
            },
            outputs=list(d.outputs),
            uses_source=d.uses_source,
            intraday_only=d.intraday_only,
            warmup_bars=d.warmup,
        )
        for name, d in INDICATORS.items()
    ]


@router.get("/charges-profiles")
def charges_profiles() -> list[ChargesProfileOut]:
    """The names a spec's ``backtest.charges_profile`` may use (rates are not exposed)."""
    return [
        ChargesProfileOut(name=p.name, description=p.description, segment=p.segment)
        for p in all_profiles().values()
    ]
