"""Request and response models (they define the OpenAPI schema the frontend client uses)."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import MAX_PASSWORD_BYTES
from app.optimise.plan import OptimiseRequest
from app.spec.base import Timeframe

# ---------------------------------------------------------------- auth


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=MAX_PASSWORD_BYTES)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    created_at: dt.datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut


# ---------------------------------------------------------------- validation


class Problem(BaseModel):
    path: list[str | int] = Field(description="JSON path into the spec; [] = the whole spec")
    location: str = Field(description="The same path as text, e.g. entry.long.conditions[0]")
    message: str


class ValidationOut(BaseModel):
    valid: bool
    errors: list[Problem]
    warnings: list[Problem]


class SpecIn(BaseModel):
    spec: dict[str, Any] = Field(description="A strategy spec (see GET /spec/schema)")


# ---------------------------------------------------------------- ai


class AiStrategyIn(BaseModel):
    text: str = Field(
        min_length=3,
        max_length=4000,
        description="The strategy in plain English, or a change to the current spec",
    )
    current_spec: dict[str, Any] | None = Field(
        default=None, description="The spec to modify (follow-ups like 'add a 2% stop-loss')"
    )


class AiStrategyOut(BaseModel):
    status: Literal["ok", "unsupported"] = Field(
        description="ok: a valid spec to review; unsupported: nothing could be built"
    )
    spec: dict[str, Any] | None = Field(description="A valid spec; null when unsupported")
    explanation: str = Field(description="The rules in plain English, or why nothing was built")
    assumptions: list[Problem] = Field(description="Choices the user didn't state, by spec path")
    unsupported: list[str] = Field(description="Parts of the request the spec can't express")
    warnings: list[Problem]
    model: str
    attempts: int = Field(description="Model calls used, including repairs")
    request_id: int


# ---------------------------------------------------------------- strategies


class StrategyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str
    latest_version: int
    created_at: dt.datetime
    updated_at: dt.datetime


class StrategyDetail(StrategyOut):
    spec: dict[str, Any]
    warnings: list[Problem] = []


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    version: int
    created_at: dt.datetime


class VersionDetail(VersionOut):
    spec: dict[str, Any]


# ---------------------------------------------------------------- reference data


class ParamOut(BaseModel):
    type: Literal["int", "float"]
    default: float
    min: float | None
    max: float | None


class IndicatorOut(BaseModel):
    name: str
    description: str
    params: dict[str, ParamOut]
    outputs: list[str]
    uses_source: bool
    intraday_only: bool
    warmup_bars: str = Field(description="Warm-up formula in terms of the params")


class ChargesProfileOut(BaseModel):
    name: str
    description: str
    segment: str = Field(description="The segment it applies to, or 'any'")


class TimeframeCoverage(BaseModel):
    timeframe: str
    first: dt.datetime
    last: dt.datetime
    bars: int


class InstrumentOut(BaseModel):
    exchange: str
    symbol: str
    key: str = Field(description="EXCHANGE:SYMBOL")
    name: str
    segment: str
    tick_size: float
    lot_size: int
    data: list[TimeframeCoverage]


# ---------------------------------------------------------------- backtests


class BacktestIn(BaseModel):
    strategy_id: int
    version: int | None = Field(default=None, description="Defaults to the latest version")
    fill_mode: Literal["next_open", "signal_close"] = "next_open"
    benchmark: str | None = Field(default="NSE:NIFTY50", description="EXCHANGE:SYMBOL or null")


RunStatus = Literal["queued", "running", "succeeded", "failed"]


class Summary(BaseModel):
    total_return: float | None = None
    cagr: float | None = None
    sharpe: float | None = None
    max_drawdown_pct: float | None = None
    win_rate: float | None = None
    trades: int | None = None
    final_equity: float | None = None


class RunOut(BaseModel):
    id: int
    strategy_id: int
    strategy_name: str
    version: int
    status: RunStatus
    progress: float
    stage: str
    params: dict[str, Any]
    error: str | None
    created_at: dt.datetime
    started_at: dt.datetime | None
    finished_at: dt.datetime | None
    duration_seconds: float | None
    summary: Summary | None
    instruments: list[str]
    timeframe: str
    start_date: dt.date
    end_date: dt.date


class DrawdownOut(BaseModel):
    max_drawdown_pct: float
    max_drawdown_value: float
    peak_date: dt.date | None
    trough_date: dt.date | None
    recovery_date: dt.date | None
    longest_duration_days: int
    longest_duration_periods: int
    current_drawdown_pct: float


class TradeStatsOut(BaseModel):
    count: int
    wins: int
    losses: int
    win_rate: float | None
    avg_win: float | None
    avg_loss: float | None
    largest_win: float | None
    largest_loss: float | None
    profit_factor: float | None = Field(description="null with no trades, or no losing trades")
    expectancy: float | None
    max_consecutive_wins: int
    max_consecutive_losses: int
    avg_holding_time: float | None = Field(description="seconds")
    avg_bars_held: float | None
    total_charges: float
    gross_pnl: float
    net_pnl: float
    long_count: int
    short_count: int


class BenchmarkOut(BaseModel):
    name: str
    total_return: float
    cagr: float | None
    volatility: float | None
    sharpe: float | None
    max_drawdown_pct: float
    excess_return: float
    alpha: float | None
    beta: float | None
    correlation: float | None


class MonthlyReturns(BaseModel):
    years: list[int]
    months: list[str]
    values: list[list[float | None]] = Field(description="[year][month] fraction or null")
    year_totals: list[float | None]


class MetricsOut(BaseModel):
    """Fractions (0.12 = 12%); null = undefined."""

    start: dt.date | None
    end: dt.date | None
    trading_days: int
    risk_free_rate: float
    initial_capital: float
    final_equity: float
    total_return: float
    cagr: float | None
    volatility: float | None
    sharpe: float | None
    sortino: float | None
    calmar: float | None
    drawdown: DrawdownOut
    trades: TradeStatsOut
    time_in_market: float
    benchmark: BenchmarkOut | None
    monthly_returns: MonthlyReturns
    strategy: str
    fill_mode: str
    fill_mode_label: str
    warmup_bars: int
    warnings: list[str]
    exit_reasons: dict[str, int]


class TradeOut(BaseModel):
    id: int
    instrument: str
    side: Literal["long", "short"]
    quantity: int
    entry_time: dt.datetime
    entry_price: float
    exit_time: dt.datetime
    exit_price: float
    charges: float
    gross_pnl: float
    net_pnl: float
    return_pct: float
    exit_reason: str
    bars_held: int


class BarsEquity(BaseModel):
    ts: list[int] = Field(description="bar open times, epoch seconds (UTC)")
    equity: list[float]
    cash: list[float]
    positions_value: list[float]


class DailyEquity(BaseModel):
    date: list[dt.date] = Field(description="first entry = initial capital, the day before")
    equity: list[float]
    drawdown: list[float]
    benchmark: list[float | None] | None


class EquityOut(BaseModel):
    bars: BarsEquity
    daily: DailyEquity


class ResultsOut(BaseModel):
    run: RunOut
    metrics: MetricsOut
    equity: EquityOut
    trades: list[TradeOut]


class EventOut(BaseModel):
    ts: dt.datetime
    instrument: str
    kind: str
    message: str


class EventsOut(BaseModel):
    total: int
    events: list[EventOut]


class PricesOut(BaseModel):
    instrument: str
    timeframe: str
    ts: list[int] = Field(description="bar open times, epoch seconds (UTC)")
    open: list[float]
    high: list[float]
    low: list[float]
    close: list[float]
    volume: list[float]


# ---------------------------------------------------------------- optimisations


class OptimisationIn(OptimiseRequest):
    """A grid search, or (with ``walk_forward``) a walk-forward analysis, of a saved version."""

    strategy_id: int
    version: int | None = Field(default=None, description="Defaults to the latest version")


class HoldoutOut(BaseModel):
    status: Literal["none", "hidden", "running", "revealed", "failed"]
    start: dt.date | None
    end: dt.date | None
    result: dict[str, Any] | None = Field(description="Only once revealed")
    revealed_at: dt.datetime | None
    earlier_reveals: int = Field(
        description="Holdouts of this strategy revealed before this one (any optimisation)"
    )


class OptimisationOut(BaseModel):
    id: int
    strategy_id: int
    strategy_name: str
    version: int
    kind: Literal["grid", "walk_forward"]
    status: RunStatus
    stage: str
    progress: float
    trials_done: int
    trials_total: int
    error: str | None
    created_at: dt.datetime
    finished_at: dt.datetime | None
    request: dict[str, Any] = Field(description="ranges, objective, fill_mode, holdout, windows")
    periods: dict[str, Any] = Field(description="optimise, holdout and walk-forward windows")
    skipped: list[str] = Field(description="Combinations left out because the spec rejects them")
    result: dict[str, Any] | None
    min_trades: int = Field(description="Below this many trades a result is flagged.")
    holdout: HoldoutOut


class TrialOut(BaseModel):
    id: int
    window: int = Field(description="-1 for a grid search; else the walk-forward window")
    values: list[float | int]
    start_date: dt.date
    end_date: dt.date
    status: RunStatus
    metrics: dict[str, Any] | None
    error: str | None


class KiteLoginUrl(BaseModel):
    url: str


class KiteSessionIn(BaseModel):
    request_token: str = Field(min_length=1, max_length=200)
    state: str = Field(min_length=1, max_length=2000)


class KiteDownloadIn(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=100)
    timeframe: Timeframe = "1d"
    start: dt.date

    @field_validator("symbols")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        out = list(dict.fromkeys(s.strip().upper() for s in v if s.strip()))
        if not out:
            raise ValueError("name at least one symbol")
        return out


class KiteDownloadRow(BaseModel):
    symbol: str
    bars: int
    error: str | None


class KiteDownloadOut(BaseModel):
    status: Literal["queued", "running", "succeeded", "failed"]
    timeframe: str
    total: int
    current: str | None = None
    results: list[KiteDownloadRow]
    error: str | None = None
    finished_at: dt.datetime | None = None


class KiteStatusOut(BaseModel):
    configured: bool = Field(description="Whether the server has a Kite API key and secret.")
    connected: bool
    kite_user: str | None
    expires_at: dt.datetime | None
    download: KiteDownloadOut | None = Field(description="The latest download, if any.")
