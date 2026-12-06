"""Property test: randomly generated condition trees round-trip losslessly."""

import json
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from app.spec import INDICATORS, dump_strategy, parse_strategy
from tests.spec.conftest import load_example

PRICE_FIELDS = ["open", "high", "low", "close", "volume"]
OPS = ["gt", "gte", "lt", "lte", "eq", "crosses_above", "crosses_below"]
DAILY_INDICATORS = [n for n, d in INDICATORS.items() if not d.intraday_only]


@st.composite
def indicator_operand(draw: st.DrawFn) -> dict[str, Any]:
    name = draw(st.sampled_from(DAILY_INDICATORS))
    d = INDICATORS[name]
    params: dict[str, Any] = {}
    for pname, p in d.params.items():
        if p.kind is int:
            params[pname] = draw(st.integers(int(p.ge), int(p.le)))
        else:
            params[pname] = draw(st.floats(p.ge, p.le, allow_nan=False))
    if name == "MACD" and params["fast"] >= params["slow"]:
        params["fast"], params["slow"] = 12, 26
    op: dict[str, Any] = {"type": "indicator", "ind": name, "params": params}
    if d.uses_source:
        op["source"] = draw(st.sampled_from(PRICE_FIELDS))
    if d.outputs:
        op["output"] = draw(st.sampled_from(d.outputs))
    if draw(st.booleans()):
        op["offset"] = draw(st.integers(0, 50))
    return op


price_operand = st.builds(
    lambda f, o: {"type": "price", "field": f, **({"offset": o} if o else {})},
    st.sampled_from(PRICE_FIELDS),
    st.integers(0, 50),
)
non_constant = st.one_of(price_operand, indicator_operand())
constant = st.builds(
    lambda v: {"type": "constant", "value": v},
    st.floats(-1e6, 1e6, allow_nan=False),
)

compare = st.builds(
    lambda left, op, right: {"type": "compare", "left": left, "op": op, "right": right},
    non_constant,
    st.sampled_from(OPS),
    st.one_of(non_constant, constant),
)

condition = st.recursive(
    compare,
    lambda children: st.one_of(
        st.builds(
            lambda cs: {"type": "all", "conditions": cs}, st.lists(children, min_size=1, max_size=3)
        ),
        st.builds(
            lambda cs: {"type": "any", "conditions": cs}, st.lists(children, min_size=1, max_size=3)
        ),
        st.builds(lambda c: {"type": "not", "condition": c}, children),
    ),
    max_leaves=12,
)


@settings(max_examples=150, deadline=None)
@given(condition)
def test_generated_conditions_round_trip(cond: dict[str, Any]) -> None:
    spec_dict = load_example("ema_crossover")
    spec_dict["entry"]["long"] = cond
    spec = parse_strategy(spec_dict)
    dumped = dump_strategy(spec)
    assert dumped == spec_dict
    assert parse_strategy(json.dumps(dumped)) == spec
