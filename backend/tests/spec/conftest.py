import copy
import json
from pathlib import Path
from typing import Any

import pytest

EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "docs" / "examples"
EXAMPLE_FILES = sorted(EXAMPLES_DIR.glob("*.json"))


def load_example(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((EXAMPLES_DIR / f"{name}.json").read_text("utf-8"))
    return copy.deepcopy(data)


@pytest.fixture
def ema() -> dict[str, Any]:
    return load_example("ema_crossover")


@pytest.fixture
def intraday() -> dict[str, Any]:
    return load_example("supertrend_intraday")
