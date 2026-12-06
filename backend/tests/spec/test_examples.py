import json
from pathlib import Path

import pytest

from app.spec import StrategySpec, dump_strategy, parse_strategy
from tests.spec.conftest import EXAMPLE_FILES


def test_there_are_five_examples() -> None:
    assert len(EXAMPLE_FILES) == 5


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda p: p.stem)
def test_example_parses(path: Path) -> None:
    spec = parse_strategy(path.read_text("utf-8"))
    assert isinstance(spec, StrategySpec)


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda p: p.stem)
def test_example_round_trip_is_lossless(path: Path) -> None:
    original = json.loads(path.read_text("utf-8"))
    spec = parse_strategy(original)
    dumped = dump_strategy(spec)
    assert dumped == original
    # And again through a JSON string, model -> JSON -> model.
    again = parse_strategy(json.dumps(dumped))
    assert again == spec
    # Lossless as JSON values: 500000 may be re-emitted as 500000.0, which is the same number.
    assert json.loads(again.model_dump_json(exclude_unset=True)) == original
