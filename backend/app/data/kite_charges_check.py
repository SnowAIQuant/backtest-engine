"""Compare our charge profiles with Kite's own calculator (run from backend/, logged in):

    uv run python -m app.data.kite_charges_check [--symbol SBIN] [--price 800] [--quantity 125]

Uses Kite's "virtual contract note" endpoint, which only *calculates* charges for hypothetical
orders: nothing is placed. Prints Kite's total next to ours for a delivery (CNC) and an
intraday (MIS) buy and sell; exits 1 if any differs by more than Rs 0.05.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from app.engine.charges import all_profiles

PRODUCTS = {"CNC": "zerodha_equity_delivery", "MIS": "zerodha_equity_intraday"}
TOLERANCE = 0.05


def orders(symbol: str, price: float, quantity: int) -> list[dict[str, Any]]:
    return [
        {
            "order_id": f"check-{product}-{side}",
            "exchange": "NSE",
            "tradingsymbol": symbol,
            "transaction_type": side,
            "variety": "regular",
            "product": product,
            "order_type": "MARKET",
            "quantity": quantity,
            "average_price": price,
        }
        for product in PRODUCTS
        for side in ("BUY", "SELL")
    ]


def kite_total(note: dict[str, Any]) -> float:
    return float(note["charges"]["total"])


def compare(
    notes: list[dict[str, Any]], sent: list[dict[str, Any]]
) -> list[tuple[str, float, float]]:
    """(label, Kite total, our total) per order, matched in order sent. Without the depository
    fee on delivery sells, which Kite's contract notes leave out."""
    profiles = all_profiles()
    rows = []
    for order, note in zip(sent, notes, strict=True):
        ours = profiles[PRODUCTS[order["product"]]].for_fill(
            buy=order["transaction_type"] == "BUY",
            price=order["average_price"],
            quantity=order["quantity"],
        )
        rows.append(
            (
                f"{order['product']} {order['transaction_type']}",
                kite_total(note),
                ours.total - ours.dp,
            )
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="SBIN")
    parser.add_argument("--price", type=float, default=800.0)
    parser.add_argument("--quantity", type=int, default=125)
    args = parser.parse_args(argv)
    from app.data.sources.kite_auth import KiteAuthError, kite_client

    sent = orders(args.symbol, args.price, args.quantity)
    try:
        # Kite prices a buy and sell sent together as an intraday trade and a lone order as
        # delivery, whatever the product says: so delivery goes one by one, intraday as a pair
        client = kite_client()
        notes = [
            n
            for batch in ([sent[0]], [sent[1]], sent[2:])
            for n in client.get_virtual_contract_note(batch)
        ]
    except KiteAuthError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    rows = compare(notes, sent)
    bad = 0
    print(f"{args.quantity} x {args.symbol} @ {args.price}")
    for label, kite, ours in rows:
        ok = abs(kite - ours) <= TOLERANCE
        bad += not ok
        print(f"  {label:9} Kite {kite:10.4f}   ours {ours:10.4f}   {'ok' if ok else 'DIFFERS'}")
    if bad:
        print("Differences found. Raw Kite breakdown:", file=sys.stderr)
        for note in notes:
            print(f"  {note.get('charges')}", file=sys.stderr)
        print(
            "Update app/core/charges.yaml and tests/engine/test_charges_profiles.py.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
