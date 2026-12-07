"""What kind of quantity each operand is, so meaningless comparisons fail at compile time.

Two non-constant operands may be compared only if they have the same unit (a price with a
price, an oscillator with an oscillator, ...). Constants are unit-less but must be within the
range the other side can take (e.g. 0-100 for an oscillator), otherwise the comparison would
be always true or always false.
"""

from __future__ import annotations

from typing import Literal

from app.spec.base import PriceField

Unit = Literal[
    "price",  # INR price level
    "volume",  # shares
    "price_delta",  # INR distance or difference (ATR, MACD on prices)
    "volume_delta",  # MACD on volume
    "oscillator",  # bounded 0..100 (RSI, STOCH, ADX/DI)
    "direction",  # +1 / -1 (Supertrend direction)
    "percent",  # percent change
    "obv",  # cumulative signed volume
]

UNIT_LABELS: dict[Unit, str] = {
    "price": "a price",
    "volume": "a volume",
    "price_delta": "a price difference/distance",
    "volume_delta": "a volume difference",
    "oscillator": "a 0-100 oscillator",
    "direction": "a +1/-1 direction",
    "percent": "a percent change",
    "obv": "on-balance volume",
}

DISCRETE_UNITS: frozenset[Unit] = frozenset({"direction"})


def price_unit(field: PriceField) -> Unit:
    return "volume" if field == "volume" else "price"


def _same_as_source(source: str | None) -> Unit:
    return "volume" if source == "volume" else "price"


def _delta_of_source(source: str | None) -> Unit:
    return "volume_delta" if source == "volume" else "price_delta"


def indicator_unit(ind: str, output: str | None, source: str | None) -> Unit:
    """Unit of one indicator output."""
    if ind in ("SMA", "EMA", "WMA", "HIGHEST", "LOWEST", "BBANDS"):
        return _same_as_source(source)
    if ind == "MACD":
        return _delta_of_source(source)
    if ind in ("RSI", "STOCH", "ADX"):
        return "oscillator"
    if ind == "ATR":
        return "price_delta"
    if ind == "SUPERTREND":
        return "direction" if output == "direction" else "price"
    if ind in ("DONCHIAN", "VWAP", "OPENING_RANGE"):
        return "price"
    if ind == "OBV":
        return "obv"
    if ind == "PCT_CHANGE":
        return "percent"
    raise KeyError(f"no unit defined for indicator {ind}")


def constant_problem(unit: Unit, value: float) -> str | None:
    """Why a constant can never be meaningfully compared with ``unit``, or None if fine."""
    if unit == "oscillator" and not 0 <= value <= 100:
        return f"{value:g} is outside the 0-100 range of {UNIT_LABELS[unit]}"
    if unit == "direction" and value not in (-1, 1):
        return f"{value:g} is not a direction; use 1 (up) or -1 (down)"
    if unit in ("price", "volume") and value < 0:
        return f"{value:g} is negative, but {UNIT_LABELS[unit]} never is"
    if unit == "percent" and value <= -100:
        return f"{value:g}% is impossible: a price cannot fall 100% or more"
    return None
