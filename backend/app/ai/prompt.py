"""What the model is told: the system prompt, the two tools and the per-request message.

Everything specific to the platform (indicators, operators, charges profiles, the spec schema)
is generated from the code, so the prompt can't drift from what the engine accepts. The system
prompt and tools never change between requests, so they are cached; anything that varies
(today's date, the instruments with data, the current spec) goes in the user message.
"""

from __future__ import annotations

import json
from functools import cache
from typing import Any, get_args

from app.engine.charges import all_profiles
from app.spec.base import MARKET_CLOSE, MARKET_OPEN, Timeframe
from app.spec.conditions import ComparisonOp
from app.spec.indicators import INDICATORS
from app.spec.schema import build_schema

SUBMIT = "submit_strategy"
CANNOT = "cannot_build"

OP_MEANING = {
    "gt": "left > right",
    "gte": "left >= right",
    "lt": "left < right",
    "lte": "left <= right",
    "eq": "left == right exactly (only for discrete values such as SUPERTREND direction)",
    "crosses_above": "left[t-1] <= right[t-1] and left[t] > right[t]",
    "crosses_below": "left[t-1] >= right[t-1] and left[t] < right[t]",
}


def _indicator_lines() -> list[str]:
    lines = []
    for name, d in INDICATORS.items():
        params = ", ".join(
            f"{p} ({pd.kind.__name__} {pd.ge}..{pd.le}, usually {pd.default})"
            for p, pd in d.params.items()
        )
        bits = [
            f"params: {params}" if params else 'no params (write "params": {})',
            "needs source" if d.uses_source else "no source",
        ]
        if d.outputs:
            bits.append(f"output required, one of: {', '.join(d.outputs)}")
        if d.intraday_only:
            bits.append("intraday timeframes only")
        bits.append(f"warm-up {d.warmup} bars")
        lines.append(f"- {name}: {d.description}. " + "; ".join(bits))
    return lines


def _profile_lines() -> list[str]:
    return [f"- {p.name} ({p.segment}): {p.description}" for p in all_profiles().values()]


@cache
def system_prompt() -> str:
    ops = "\n".join(f"- {op}: {OP_MEANING[op]}" for op in get_args(ComparisonOp))
    timeframes = ", ".join(get_args(Timeframe))
    return f"""\
You turn a trader's plain-English description of a trading strategy into a strategy spec: \
the JSON document that the backtesting platform runs. The platform backtests rule-based \
strategies on Indian equities (NSE/BSE cash market). There is no user code: only what the \
spec can express can be tested.

Finish every request by calling exactly one tool:
- `{SUBMIT}` with a complete spec, when the core of the request can be expressed. Parts \
that can't be expressed go in `unsupported`; choices you made that the user didn't state go \
in `assumptions`.
- `{CANNOT}` when the core idea can't be expressed at all (for example it needs news, \
fundamentals, options data, machine learning, other instruments' signals, or anything \
outside price/volume indicators), or the text isn't a trading strategy.
Do not answer in prose instead of calling a tool.

# How the platform works (defaults the user may not mention)
- Signals are evaluated on the close of bar t; orders fill at the open of bar t+1. A strategy \
never sees future bars.
- NSE session: {MARKET_OPEN}-{MARKET_CLOSE} IST. Times in the spec are IST "HH:MM"; dates are \
"YYYY-MM-DD". Daily bars are one session.
- One position per instrument at a time, no pyramiding, no leverage. Entry signals are \
ignored while a position is open.
- Segments: "equity_delivery" (long only, any timeframe incl. 1d) and "equity_intraday" \
(intraday timeframe required, shorts allowed, exit.square_off_time required, e.g. "15:15"). \
Shorting delivery equity is not possible: a short strategy must be intraday.
- Timeframes: {timeframes}. "session" rules are only allowed with intraday timeframes.
- Stops and targets: pct (percent, 2 = 2%), points, atr (multiple of ATR measured on the \
entry bar), and for targets risk_reward (a multiple of the stop distance; needs stop_loss). \
Trailing stops use pct, points or atr. time_exit counts bars in the trade. If a stop and a \
target are both hit in one bar the stop is assumed. Whichever exit triggers first closes the \
trade.
- Sizing: fixed_quantity (shares), fixed_capital (INR per trade, at most initial capital), \
percent_equity, risk_percent (needs exit.stop_loss).
- Percent fields are percent, not fractions: 1.5 means 1.5%.
- Indicators are NaN while warming up, and a condition on NaN never fires.

# Operators (compare.op)
{ops}

# Indicators (the only ones available; params must always be written out)
{chr(10).join(_indicator_lines())}

# Charges profiles (backtest.charges_profile; use one matching the segment)
{chr(10).join(_profile_lines())}

# Writing the spec
- Follow the tool's JSON Schema exactly; unknown keys are rejected. Integer fields need \
integers (14, not 14.0).
- Every indicator operand lists all its params explicitly, plus "source" and "output" when \
the indicator needs them.
- Use only instruments listed in the request as having market data, and a backtest date \
range inside their coverage, unless the user asks for something specific.
- metadata.version and metadata.created_by are set by the server; write 1 and "ai".
- When unstated, choose sensible defaults and list each one in `assumptions`: instrument, \
timeframe, segment, indicator periods, backtest dates (the most recent ~5 years of available \
daily data, ~1 year for intraday), initial capital 500000, sizing, slippage (\
{{"type": "pct", "percent": 0.05}}), charges profile, square-off "15:15" for intraday.
- When a current spec is given, change only what the user asks and keep everything else \
exactly as it is (names, values, key order). The explanation should say what changed.
- Each assumption is one short sentence. Give `location` as the spec path it concerns \
(like "exit.stop_loss" or "entry.long.conditions[1].right"), or "" if it concerns the whole \
strategy.
- `explanation` describes the rules in plain English for a trader: when it buys or sells \
short, when it exits, how much it trades and what is tested. A few short sentences or \
bullet points, no JSON.

If your spec is rejected, you get the validation errors back as the tool result. Fix them \
and call `{SUBMIT}` again with the whole corrected spec.
"""


def _spec_schema() -> dict[str, Any]:
    """The spec schema with its root moved into $defs, so a tool input can reference it."""
    schema = build_schema()
    defs = dict(schema["$defs"])
    defs["StrategySpec"] = {
        k: v
        for k, v in schema.items()
        if k not in ("$defs", "$schema", "$id") and not k.startswith("x-")
    }
    return defs


@cache
def tools() -> list[dict[str, Any]]:
    item = {
        "type": "object",
        "properties": {
            "location": {"type": "string", "description": "Spec path, or '' for the whole"},
            "text": {"type": "string"},
        },
        "required": ["location", "text"],
        "additionalProperties": False,
    }
    return [
        {
            "name": SUBMIT,
            "description": (
                "Submit the strategy spec for the user's request, with a plain-English "
                "explanation, the assumptions made and the parts that can't be expressed."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "spec": {"$ref": "#/$defs/StrategySpec"},
                    "explanation": {"type": "string"},
                    "assumptions": {"type": "array", "items": item},
                    "unsupported": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Parts of the request the spec can't express",
                    },
                },
                "required": ["spec", "explanation", "assumptions", "unsupported"],
                "additionalProperties": False,
                "$defs": _spec_schema(),
            },
        },
        {
            "name": CANNOT,
            "description": "Use when the core of the request can't be expressed as a spec.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string", "description": "Why, in one or two sentences"},
                    "unsupported": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["reason", "unsupported"],
                "additionalProperties": False,
            },
        },
    ]


def user_message(
    text: str,
    current: dict[str, Any] | None,
    instruments: list[str],
    today: str,
) -> str:
    parts = [f"Today is {today}."]
    if instruments:
        parts.append("Instruments with market data:\n" + "\n".join(f"- {i}" for i in instruments))
    else:
        parts.append("No market data is loaded yet; pick a liquid NSE stock and say so.")
    if current is not None:
        parts.append(
            "Current strategy spec:\n```json\n" + json.dumps(current, indent=1) + "\n```\n"
            "Modify it as the user asks."
        )
    parts.append(f"The user's request:\n<request>\n{text}\n</request>")
    return "\n\n".join(parts)
