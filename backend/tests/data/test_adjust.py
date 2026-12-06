import datetime as dt

import pytest

from app.data.adjust import adjust_bars
from app.data.types import CorporateAction
from tests.data.conftest import daily


def test_bonus_one_for_one_halves_earlier_prices() -> None:
    bars = daily(["2024-03-20", "2024-03-21", "2024-03-22"], price=100)
    bonus = CorporateAction(dt.date(2024, 3, 22), "bonus", ratio_new=1, ratio_old=1)
    adj = adjust_bars(bars, [bonus])
    assert list(adj["close"]) == [50.5, 50.5, 101.0]
    assert list(adj["volume"]) == [2000.0, 2000.0, 1000.0]
    # Raw frame untouched.
    assert list(bars["close"]) == [101.0, 101.0, 101.0]


def test_split_and_bonus_compound() -> None:
    bars = daily(["2024-03-20", "2024-03-21", "2024-03-22"], price=100)
    split = CorporateAction(dt.date(2024, 3, 21), "split", ratio_new=5, ratio_old=1)  # FV 10 -> 2
    bonus = CorporateAction(dt.date(2024, 3, 22), "bonus", ratio_new=1, ratio_old=2)  # 1 for 2
    adj = adjust_bars(bars, [split, bonus])
    # Day 1: x 1/5 x 2/3; day 2: x 2/3; day 3 unchanged.
    assert adj["open"].tolist() == pytest.approx([100 / 5 * 2 / 3, 100 * 2 / 3, 100])


def test_dividends_do_not_adjust_prices() -> None:
    bars = daily(["2024-03-20", "2024-03-21"])
    div = CorporateAction(dt.date(2024, 3, 21), "dividend", amount=10)
    assert adjust_bars(bars, [div]).equals(bars)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"kind": "split", "ratio_new": 0, "ratio_old": 1},
        {"kind": "bonus", "ratio_new": 1},
        {"kind": "dividend"},
        {"kind": "dividend", "amount": -1},
    ],
)
def test_invalid_actions_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        CorporateAction(dt.date(2024, 1, 1), **kwargs)  # type: ignore[arg-type]
