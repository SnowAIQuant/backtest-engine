import json

from app.spec import INDICATORS
from app.spec.schema import SCHEMA_PATH, build_schema, render_schema


def test_checked_in_schema_is_up_to_date() -> None:
    assert SCHEMA_PATH.read_text("utf-8") == render_schema(), (
        "docs/strategy-spec.schema.json is stale; run `uv run python -m app.spec.schema`"
    )


def test_schema_lists_every_indicator() -> None:
    schema = build_schema()
    assert set(schema["x-indicator-registry"]) == set(INDICATORS)
    text = json.dumps(schema)
    for name in INDICATORS:
        assert f"{name}Operand" in text


def test_union_nodes_use_type_discriminator() -> None:
    defs = build_schema()["$defs"]
    for name in ("Compare", "All", "AnyOf", "Not", "PriceOperand", "ConstantOperand"):
        assert "type" in defs[name]["required"], name
