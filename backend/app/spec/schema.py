"""Export the strategy spec JSON Schema (plus the indicator registry) for the frontend and AI.

Run: ``uv run python -m app.spec.schema`` from backend/.
"""

import json
from pathlib import Path
from typing import Any

from app.spec.base import SPEC_VERSION
from app.spec.indicators import INDICATORS
from app.spec.strategy import StrategySpec

SCHEMA_PATH = Path(__file__).resolve().parents[3] / "docs" / "strategy-spec.schema.json"


def indicator_registry() -> dict[str, Any]:
    return {
        name: {
            "description": d.description,
            "params": {
                p: {"type": pd.kind.__name__, "default": pd.default, "min": pd.ge, "max": pd.le}
                for p, pd in d.params.items()
            },
            "outputs": list(d.outputs),
            "uses_source": d.uses_source,
            "intraday_only": d.intraday_only,
            "warmup_bars": d.warmup,
        }
        for name, d in INDICATORS.items()
    }


def build_schema() -> dict[str, Any]:
    schema = StrategySpec.model_json_schema(mode="validation")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://backtesting-engine.local/schemas/strategy-spec-{SPEC_VERSION}.json",
        **schema,
        "x-indicator-registry": indicator_registry(),
    }


def render_schema() -> str:
    return json.dumps(build_schema(), indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    SCHEMA_PATH.write_text(render_schema(), encoding="utf-8")
    print(f"wrote {SCHEMA_PATH}")


if __name__ == "__main__":
    main()
