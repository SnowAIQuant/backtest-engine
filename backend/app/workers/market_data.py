"""Prices for background jobs: whatever is missing is downloaded with the owner's Kite login."""

from __future__ import annotations

from app.core.config import get_settings
from app.core.db import session_factory
from app.data.calendar import IST
from app.data.kite_session import redis_store
from app.data.market import Market
from app.engine.inputs import load_window
from app.spec import StrategySpec


def market_for(user_id: int) -> Market:
    return Market(user_id, redis_store, get_settings(), session_factory())


def ensure_inputs(market: Market, spec: StrategySpec, warmup_bars: int) -> None:
    """Store the bars ``load_inputs`` will read. Starting at 1 January means that runs with
    slightly different warm-ups (an optimisation's trials) don't each download again."""
    start = load_window(spec, warmup_bars)[0].astimezone(IST).date().replace(month=1, day=1)
    for inst in spec.universe.instruments:
        market.ensure(inst.exchange, inst.symbol, spec.timeframe, start, spec.backtest.end_date)
