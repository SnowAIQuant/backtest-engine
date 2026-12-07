# Indicator library

Code: `backend/app/indicators/`. The parameter schemas, outputs and warm-up formulas live in the
spec registry (`backend/app/spec/indicators.py`), and the indicator table is in
[strategy-spec.md](strategy-spec.md#indicator-registry). A test fails if an indicator is
registered but not implemented, or the other way round.

## Two implementations, one answer

```python
from app.indicators import compute, create, Context

# Vectorized: every output over a whole bar frame (columns ts, open, high, low, close, volume).
out = compute("MACD", bars, {"fast": 12, "slow": 26, "signal": 9}, source="close")
out["signal"]                     # numpy array, NaN during warm-up

# Incremental: one bar at a time, for the event-driven engine.
macd = create("MACD", {"fast": 12, "slow": 26, "signal": 9}, source="close")
for bar in handler.stream():
    line, signal, hist = macd.update(bar)   # values in macd.outputs order
```

- Single-output indicators use the output name `"value"`.
- `Context(timeframe_minutes=…)` is needed only by `OPENING_RANGE`.

The tests check that both versions return the same numbers:
- NaN in exactly the same places, and values equal to within a relative tolerance of 1e-9,
  which only allows for floating-point summation order;
- for every indicator, on default and edge-case parameters;
- in a property test over random parameters, random series lengths (including shorter than the
  warm-up), and flat price stretches.

## Conventions

These follow TA-Lib, which is the reference.

| Indicator | Convention |
|---|---|
| EMA | Seeded with the SMA of the first `period` values; then `y = (1 − α)·y + α·x`, α = 2/(n+1). |
| RSI, ATR, ADX | Wilder smoothing. ATR's first value is the mean of the first `period` true ranges, starting at bar 2 because TR needs the previous close. |
| ADX | +DM/−DM/TR running sums, seeded with `period − 1` values. ADX is first published on bar 2·period. |
| MACD | Both EMAs are first published on bar `slow`. The fast EMA is seeded with the mean of the `fast` closes ending there. We publish the MACD line from bar `slow`; TA-Lib hides it until the signal exists. |
| STOCH | Slow %K = SMA(`k_smooth`) of fast %K; %D = SMA(`d_period`) of %K. |
| BBANDS | Population standard deviation. |
| OBV | Starts at the first bar's volume. |
| Supertrend | TradingView formulation: the bands ratchet, the trend starts at +1, and it flips when the close crosses the opposite band from the previous bar. |
| VWAP | Typical price (H+L+C)/3. Resets on each IST trading day. |
| Opening range | Includes bars starting before 09:15 + `minutes`. Available from the close of the range's last bar, so a breakout on the next bar can register as a cross. |

## Warm-up and undefined values

- **Warm-up.** Each registry entry has a `warmup` expression, e.g. `"slow + signal - 1"`. It is
  the number of bars before *every* output has a value. Some multi-output indicators publish
  part of their outputs earlier (the MACD line, the DI lines, %K). The tests check the
  declared warm-up against the implementations.
- **Undefined values are NaN.** These are not zero or 50, because a made-up value would trigger
  trades:
  - RSI with no price movement;
  - a stochastic over a flat high–low range (e.g. a circuit-locked stock);
  - VWAP with zero volume (indices carry no volume);
  - percent change from a zero base.
- **Conditions** (`app/engine/logic.py`). A comparison involving NaN is *unknown*. Unknown
  propagates through `all`/`any`/`not` (three-valued logic), and a rule fires only when it is
  definitely true. So `not (RSI < 30)` stays silent during warm-up instead of firing.
  `crosses_above`/`crosses_below` also need the previous bar's values.

## Validation

| Check | How |
|---|---|
| Against TA-Lib | SMA, EMA, WMA, RSI, MACD, BBANDS, ATR, ADX/±DI, STOCH, OBV, MAX/MIN (HIGHEST, LOWEST, Donchian), ROC (PCT_CHANGE). Several parameter sets on synthetic data; values agree to 1e-9 and first-value positions match. TA-Lib is a dev-only dependency. |
| Real data | The same comparison on 10 years of RELIANCE daily bars agrees to about 1e-12. |
| Hand-calculated | SMA, EMA, WMA, RSI, ATR, OBV, percent change, highest/lowest, VWAP session reset, opening range (5m and 15m bars), Supertrend flipping on a crash. |

## Adding an indicator

1. Add an `IndicatorDef` to `app/spec/indicators.py`: params, outputs, `uses_source`, `warmup`.
2. Implement a vectorized function and an `Incremental` class, and register both in
   `app/indicators/registry.py`.
3. Run `make schema`. The equivalence and warm-up tests pick it up automatically; add
   reference or hand-calculated tests.
