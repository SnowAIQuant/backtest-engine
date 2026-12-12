"""The shipped Zerodha profiles against a hand-worked contract note.

A Rs 1,00,000 buy and sell (verified rates in app/core/charges.yaml, 2026-12-12):

Delivery buy:  STT 100 + NSE 3.07 + SEBI 0.10 + GST 18% x 3.17 = 0.5706 + stamp 15
               = 118.7406
Delivery sell: STT 100 + NSE 3.07 + SEBI 0.10 + GST 0.5706 + DP 15.34   = 119.0806
Intraday buy:  brokerage min(0.03% = 30, 20) = 20 + NSE 3.07 + SEBI 0.10
               + GST 18% x 23.17 = 4.1706 + stamp 3                     = 30.3406
Intraday sell: brokerage 20 + STT 25 + NSE 3.07 + SEBI 0.10 + GST 4.1706 = 52.3406

If a rate changes, update charges.yaml AND this worked example together.
"""

from __future__ import annotations

import pytest

from app.engine.charges import all_profiles


@pytest.mark.parametrize(
    ("profile", "buy", "expected"),
    [
        ("zerodha_equity_delivery", True, 118.7406),
        ("zerodha_equity_delivery", False, 119.0806),
        ("zerodha_equity_intraday", True, 30.3406),
        ("zerodha_equity_intraday", False, 52.3406),
    ],
)
def test_contract_note(profile: str, buy: bool, expected: float) -> None:
    charges = all_profiles()[profile].for_fill(buy=buy, price=1000.0, quantity=100)
    assert charges.total == pytest.approx(expected, abs=1e-6)


def test_small_intraday_order_pays_percentage_brokerage() -> None:
    # Rs 50,000: 0.03% = 15 < 20
    c = all_profiles()["zerodha_equity_intraday"].for_fill(buy=True, price=500.0, quantity=100)
    assert c.brokerage == pytest.approx(15.0)
