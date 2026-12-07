# Strategy spec (v1.0)

A strategy is one JSON document. The rule builder, the node editor and the natural-language
assistant all produce this document, and the engine runs nothing else. There is no
user-written code.

- **Models:** `backend/app/spec/` (Pydantic v2). These are the source of truth.
- **JSON Schema:** [`strategy-spec.schema.json`](strategy-spec.schema.json), generated from
  the models (`make schema` in `backend/`). A test fails if the file is out of date.
- **Examples:** [`examples/`](examples/). Every example is parsed and round-tripped in the tests.

```python
from app.spec import parse_strategy, dump_strategy, format_errors

spec = parse_strategy(json_text_or_dict)   # raises pydantic.ValidationError
data = dump_strategy(spec)                  # exactly the fields that were given
```

## Conventions

| Rule | Why |
|---|---|
| Every node in a union has a `type` field (`"compare"`, `"indicator"`, `"pct"`, …). | The node editor can switch on it, and an LLM can't produce an ambiguous node. |
| Unknown keys are rejected everywhere. | Typos like `"stoploss"` fail loudly instead of being ignored. |
| Indicator parameters are always explicit. The registry's defaults are suggestions for the UI and LLM. They are never filled in silently. | The spec says exactly what runs. |
| Percentages are written as percent: `1.5` means 1.5%. Fields holding them are named `percent`. | One convention, no 0.015 vs 1.5 confusion. |
| Times are IST wall-clock strings `"HH:MM"`. Dates are `"YYYY-MM-DD"`. | Readable, and the times compare correctly as strings. |
| Integer fields are strict (`14`, not `14.0` or `"14"`). | No silent coercion. |
| Parsed specs are immutable. | The engine can't mutate a spec mid-run. |

## Top level

```json
{
  "spec_version": "1.0",
  "metadata":  { "name": "…", "description": "…", "version": 1, "created_by": "user-123" },
  "universe":  { "instruments": [ … ], "segment": "equity_intraday" },
  "timeframe": "5m",
  "entry":     { "long": <condition>, "short": <condition> },
  "exit":      { "long": <condition>, "short": <condition>, "stop_loss": …, "target": …,
                 "trailing_stop": …, "time_exit": …, "square_off_time": "15:15" },
  "sizing":    { "type": "risk_percent", "percent": 1 },
  "session":   { "trading_window": {…}, "no_new_entries_after": "14:45", "max_trades_per_day": 3 },
  "backtest":  { "start_date": "…", "end_date": "…", "initial_capital": 500000,
                 "slippage": {…}, "charges_profile": "zerodha_equity_intraday" }
}
```

- `spec_version` is the version of this format. `metadata.version` is the strategy's own
  revision number (an integer ≥ 1, bumped on each edit).
- `session` is optional and only allowed with intraday timeframes.

## Universe and timeframe

```json
"universe": {
  "instruments": [{ "type": "equity", "exchange": "NSE", "symbol": "M&M" }],
  "segment": "equity_delivery"
}
```

- `exchange`: `NSE` or `BSE`. `symbol`: the upper-case trading symbol. Duplicates are rejected.
- `segment`: `equity_intraday` or `equity_delivery`.
- `timeframe`: `1m`, `3m`, `5m`, `15m`, `30m`, `1h` or `1d`.
- **F&O extension point:** add `future` and `option` variants to the `Instrument` union and new
  `Segment` values. Existing specs stay valid.

## Operands

| `type` | Fields | Example |
|---|---|---|
| `price` | `field` (open/high/low/close/volume), `offset` (default 0) | `{"type":"price","field":"high","offset":1}` = the previous bar's high |
| `constant` | `value` (finite number) | `{"type":"constant","value":30}` |
| `indicator` | `ind`, `params`, `source`\*, `output`\*, `offset` | `{"type":"indicator","ind":"RSI","params":{"period":14},"source":"close"}` |

`offset: N` means "the value N bars ago" (0–1000). On bar *t* the engine only ever sees
bars ≤ *t* (no look-ahead).

### Indicator registry

\* `source` is **required** for indicators that read one price series and **forbidden** for
the others. `output` is **required** for multi-output indicators and **forbidden** for the
others.

| `ind` | params (default) | `source` | `output` | warm-up (bars) | Notes |
|---|---|---|---|---|---|
| `SMA`, `EMA`, `WMA` | `period` (20) | yes | – | period | EMA is seeded with the SMA of the first `period` values |
| `RSI` | `period` (14) | yes | – | period + 1 | Wilder; 0–100 |
| `MACD` | `fast` (12), `slow` (26), `signal` (9) | yes | `macd`, `signal`, `histogram` | slow + signal − 1 | `fast < slow`; TA-Lib alignment |
| `BBANDS` | `period` (20), `std_dev` (2.0) | yes | `upper`, `middle`, `lower` | period | population std dev |
| `ATR` | `period` (14) | no | – | period + 1 | Wilder |
| `ADX` | `period` (14) | no | `adx`, `plus_di`, `minus_di` | 2 × period | Wilder; 0–100 |
| `STOCH` | `k_period` (14), `k_smooth` (3), `d_period` (3) | no | `k`, `d` | k_period + k_smooth + d_period − 2 | 0–100; undefined over a flat range |
| `SUPERTREND` | `period` (10), `multiplier` (3.0) | no | `value`, `direction` | period + 1 | direction is +1 or −1 |
| `DONCHIAN` | `period` (20) | no | `upper`, `middle`, `lower` | period | highest high / lowest low |
| `OBV` | none | no | – | 1 | starts at the first bar's volume |
| `HIGHEST`, `LOWEST` | `period` (20) | yes | – | period | rolling max / min, including the current bar |
| `PCT_CHANGE` | `period` (1) | yes | – | period + 1 | percent: 5 means +5% |
| `VWAP` | none (`"params": {}`) | no | – | per session | intraday only; resets each session; undefined while volume is 0 (indices) |
| `OPENING_RANGE` | `minutes` (15) | no | `high`, `low` | per session | intraday only; `minutes` must be a multiple of the timeframe; available from the close of the range's last bar |

Periods are integers from 1 to 500. The full bounds and warm-up formulas are in the schema's
`x-indicator-registry`. Until an indicator has warmed up, or when its value is undefined, it is
NaN, and any condition using it is *unknown*. Unknown propagates through `all`/`any`/`not`, and
a rule only fires when it is definitely true, so `not (RSI < 30)` does not fire during warm-up.
Implementations: `backend/app/indicators/` (see [indicators.md](indicators.md)).
To add an indicator, add an `IndicatorDef` in `app/spec/indicators.py`. The operand model and
the schema are generated from it.

## Conditions

A condition is a tree:

| `type` | Fields | Meaning |
|---|---|---|
| `compare` | `left`, `op`, `right` | Leaf comparison |
| `all` | `conditions` (≥ 1) | AND |
| `any` | `conditions` (≥ 1) | OR |
| `not` | `condition` | NOT |

`op`: `gt`, `gte`, `lt`, `lte`, `eq`, `crosses_above`, `crosses_below`.

- `crosses_above`: `left[t-1] <= right[t-1]` and `left[t] > right[t]`. `crosses_below` mirrors it.
- `eq` is exact. It is meant for discrete values (e.g. Supertrend `direction`), not for
  comparing prices.
- Comparing two constants is rejected. Trees may be at most 8 levels deep and 200 nodes in total.

```json
{
  "type": "all",
  "conditions": [
    { "type": "compare",
      "left":  { "type": "price", "field": "close" },
      "op": "gt",
      "right": { "type": "indicator", "ind": "SMA", "params": { "period": 200 }, "source": "close" } },
    { "type": "compare",
      "left":  { "type": "indicator", "ind": "RSI", "params": { "period": 2 }, "source": "close" },
      "op": "lt",
      "right": { "type": "constant", "value": 10 } }
  ]
}
```

## Entry and exit

- `entry.long` / `entry.short`: at least one is required. **Shorts are only allowed in
  `equity_intraday`**, because delivery equity can't be shorted.
- `exit.long` / `exit.short`: optional signal exits. Each needs the matching entry side.
- Built-in exits (all optional). Whichever triggers first closes the trade:

| Field | Variants |
|---|---|
| `stop_loss` | `{"type":"pct","percent":1}`, `{"type":"points","points":5}`, `{"type":"atr","multiple":2,"period":14}` |
| `target` | the same, plus `{"type":"risk_reward","ratio":2}` (a multiple of the stop distance; needs `stop_loss`) |
| `trailing_stop` | `pct`, `points` or `atr` |
| `time_exit` | `{"type":"bars","bars":10}`: exit after N bars in the trade |
| `square_off_time` | `"15:15"`. **Required** for `equity_intraday` and **not allowed** for delivery. It must fall within the trading window. |

ATR distances are measured on the entry bar.

**Execution intent (implemented by the engine in a later step):** signals are evaluated at
the close of bar *t* and orders fill at the open of bar *t+1*. One position per instrument at
a time (no pyramiding). Entry signals are ignored while a position is open.

## Position sizing (`sizing`)

| `type` | Field | Quantity |
|---|---|---|
| `fixed_quantity` | `quantity` | always N shares |
| `fixed_capital` | `amount` (INR, ≤ initial capital) | floor(amount / price) |
| `percent_equity` | `percent` | floor(equity × % / price) |
| `risk_percent` | `percent` | floor(equity × % / stop distance). Needs `exit.stop_loss` |

## Session (intraday timeframes only)

```json
"session": {
  "trading_window": { "start": "09:30", "end": "15:15" },
  "no_new_entries_after": "14:45",
  "max_trades_per_day": 4
}
```

- The window must lie within 09:15–15:30, with start before end. It defaults to the full session.
- `no_new_entries_after` must be after the window start and no later than its end.

## Backtest settings

```json
"backtest": {
  "start_date": "2023-01-01",
  "end_date": "2024-12-31",
  "initial_capital": 500000,
  "slippage": { "type": "pct", "percent": 0.03 },
  "charges_profile": "zerodha_equity_intraday"
}
```

- `slippage`: `{"type":"pct","percent":…}` (0–5) or `{"type":"ticks","ticks":N}`. The tick
  size comes from the instrument.
- `charges_profile`: the name of a profile in the fees config (brokerage, STT, exchange
  charges, SEBI fee, GST, stamp duty). The spec never contains rates. Whether the profile
  exists is checked when the run starts, not by the spec.

## Errors

`format_errors(exc)` turns a `ValidationError` into one line per problem, with a path that
mirrors the JSON:

```
entry.long.left: unknown ind 'RSX'; expected one of: 'SMA', 'EMA', 'WMA', 'RSI', …
entry.long.right.params.period: Input should be greater than or equal to 1
entry.long.left.params.fast: Extra inputs are not permitted
sizing: unknown type 'lots'; expected one of: 'fixed_quantity', 'fixed_capital', …
(spec): segment 'equity_intraday' requires exit.square_off_time, e.g. '15:15'; …
```

Field-level errors are reported first. Cross-field rules (segment vs timeframe, square-off,
sizing dependencies, indicator vs timeframe) run only once every field is individually valid,
and they are then reported together.

## Round-tripping

`dump_strategy(parse_strategy(x)) == x` for any valid `x`: defaults are not added on output.
Values survive the round trip, but their text may not: a whole number written for a decimal
field (e.g. `500000` for capital) comes back as `500000.0`, which is the same JSON number.

## Examples

| File | Shows |
|---|---|
| [`ema_crossover.json`](examples/ema_crossover.json) | Daily delivery, `crosses_above`/`crosses_below`, pct stop |
| [`rsi_mean_reversion.json`](examples/rsi_mean_reversion.json) | `all`/`any` groups, constants, `offset`, time exit |
| [`bollinger_breakout.json`](examples/bollinger_breakout.json) | Multi-output indicator, volume filter, ATR stop + risk-reward target, risk sizing |
| [`supertrend_intraday.json`](examples/supertrend_intraday.json) | Long and short intraday, trailing stop, session rules, square-off |
| [`opening_range_breakout.json`](examples/opening_range_breakout.json) | `OPENING_RANGE`, `VWAP`, `not`, one trade a day |
