"""Brokerage, taxes and fees per fill, from profiles in ``app/core/charges.yaml``."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

CHARGES_FILE = Path(__file__).resolve().parents[1] / "core" / "charges.yaml"
CRORE = 10_000_000.0


@dataclass(frozen=True)
class ChargeBreakdown:
    brokerage: float = 0.0
    stt: float = 0.0
    exchange: float = 0.0
    sebi: float = 0.0
    gst: float = 0.0
    stamp_duty: float = 0.0
    dp: float = 0.0

    @property
    def total(self) -> float:
        return (
            self.brokerage
            + self.stt
            + self.exchange
            + self.sebi
            + self.gst
            + self.stamp_duty
            + self.dp
        )


@dataclass(frozen=True)
class ChargesProfile:
    name: str
    description: str
    segment: str
    brokerage_pct: float
    brokerage_max: float
    stt_buy_pct: float
    stt_sell_pct: float
    exchange_txn_pct: float
    sebi_per_crore: float
    gst_pct: float
    stamp_buy_pct: float
    stamp_sell_pct: float
    dp_per_sell: float

    def for_fill(self, *, buy: bool, price: float, quantity: int) -> ChargeBreakdown:
        """Charges for one executed order of ``quantity`` at ``price``."""
        turnover = price * quantity
        if turnover <= 0:
            return ChargeBreakdown()
        brokerage = turnover * self.brokerage_pct / 100
        if self.brokerage_max > 0:
            brokerage = min(brokerage, self.brokerage_max)
        exchange = turnover * self.exchange_txn_pct / 100
        sebi = turnover * self.sebi_per_crore / CRORE
        return ChargeBreakdown(
            brokerage=brokerage,
            stt=turnover * (self.stt_buy_pct if buy else self.stt_sell_pct) / 100,
            exchange=exchange,
            sebi=sebi,
            gst=(brokerage + exchange + sebi) * self.gst_pct / 100,
            stamp_duty=turnover * (self.stamp_buy_pct if buy else self.stamp_sell_pct) / 100,
            dp=0.0 if buy else self.dp_per_sell,
        )


def _profile(name: str, raw: dict[str, Any]) -> ChargesProfile:
    try:
        return ChargesProfile(
            name=name,
            description=str(raw.get("description", "")),
            segment=str(raw.get("segment", "any")),
            brokerage_pct=float(raw["brokerage"]["pct"]),
            brokerage_max=float(raw["brokerage"].get("max_per_order", 0)),
            stt_buy_pct=float(raw["stt"]["buy_pct"]),
            stt_sell_pct=float(raw["stt"]["sell_pct"]),
            exchange_txn_pct=float(raw["exchange_txn_pct"]),
            sebi_per_crore=float(raw["sebi_per_crore"]),
            gst_pct=float(raw["gst_pct"]),
            stamp_buy_pct=float(raw["stamp_duty"]["buy_pct"]),
            stamp_sell_pct=float(raw["stamp_duty"]["sell_pct"]),
            dp_per_sell=float(raw.get("dp_per_sell", 0)),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"charges profile {name!r} is malformed: {exc}") from exc


def load_profiles(path: Path = CHARGES_FILE) -> dict[str, ChargesProfile]:
    data = yaml.safe_load(path.read_text("utf-8"))
    return {name: _profile(name, raw) for name, raw in data["profiles"].items()}


@lru_cache
def _default_profiles() -> dict[str, ChargesProfile]:
    return load_profiles()


def all_profiles() -> dict[str, ChargesProfile]:
    """Every profile in ``app/core/charges.yaml``, by name."""
    return dict(_default_profiles())


def get_profile(name: str) -> ChargesProfile:
    profiles = _default_profiles()
    if name not in profiles:
        raise ValueError(
            f"unknown charges profile {name!r}; available: {', '.join(sorted(profiles))}"
        )
    return profiles[name]
