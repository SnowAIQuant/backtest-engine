# Strategy compiler

Code: `backend/app/engine/compiler.py`, `evaluator.py`, `units.py`, `logic.py`.

```python
from app.engine.compiler import compile_strategy, CompileError

plan = compile_strategy(spec)        # spec: a validated StrategySpec
plan.warmup_bars                     # bars until every rule operand can have a value
plan.warnings                        # e.g. 'eq' on continuous values

state = plan.new_state()             # one per instrument
for bar in handler.stream():         # bars strictly in time order
    state.update(bar)
    if state.evaluate("entry.long"): ...
    atr = state.value("exit.stop_loss.atr")   # ATR for an ATR-based stop, if the spec uses one
```

## What compiling does

1. **Collects indicator instances**, deduplicated by (indicator, params, source):
   - `EMA(20) on close` used in the entry and the exit, at different offsets, is computed once;
   - MACD's `macd` and `signal` outputs share one instance;
   - ATR-based stops, targets and trailing stops add `ATR(period)`, and share it with any
     identical ATR in the conditions.
2. **Sizes history buffers.** Each series (a price field or an indicator output) keeps just
   enough history for its deepest use: `offset + 1` values, plus one more for crossings,
   which also read the previous bar.
3. **Computes the warm-up**: the largest of (indicator warm-up + offset, + 1 for a crossing)
   over every operand, and over ATR exits. Examples: `close > 0` → 1;
   `close crosses_above SMA(20)[2 bars ago]` → 23; an ATR(14) stop → 15. The engine uses it to
   know how much history to load before the start date.
4. **Checks operands**, then builds the evaluator tree.

## Evaluation

- Rules are evaluated on the bar just fed, using only bars already fed. There is no
  look-ahead by construction, and bars must arrive in strictly increasing time order.
- `offset: N` reads the value N bars ago. `crosses_above(a, b)` means
  `a[t-1] <= b[t-1] and a[t] > b[t]`; `crosses_below` mirrors it. With offsets, `t` shifts
  by N on that operand.
- **Missing values.** A comparison involving a missing value (warm-up, not enough history, or
  an undefined indicator value) is *unknown*. Unknown propagates through `all` / `any` /
  `not` (three-valued logic), and a rule fires only when it is definitely true. So
  `not (RSI < 30)` stays silent during warm-up. `state.truth(rule)` exposes the three-valued
  result, for debugging and tests.

## Compile-time rejections (`CompileError`)

Every problem is listed with its location, e.g.
`entry.long.conditions[0]: volume gt close: cannot compare a volume with a price`.

| Rule | Example rejected |
|---|---|
| Non-constant operands must have the same unit: price, volume, price difference (ATR, MACD), 0–100 oscillator (RSI, STOCH, ADX/DI), ±1 direction, percent, OBV | `RSI > close`, `volume > close`, `ATR < close`, `MACD > close` |
| Constants must be within the range of the other side | `RSI > 150`, `direction eq 2`, `close > -5`, `PCT_CHANGE < -100` |
| No comparing a value with itself (same series and offset) | `close > close`; `close > close[1]` is fine |

Price-like series of every kind compare freely with each other: close, SMA/EMA of a price,
Bollinger bands, Donchian, VWAP, opening range and the Supertrend line.

`eq` between continuous values is allowed but produces a **warning**, because exact float
equality rarely happens. `eq` on Supertrend `direction` (discrete) does not warn. This is the
open question from Step 2: say if it should become an error.

## Tests (`backend/tests/engine/`)

- **Table-driven**: every operator against a constant, including touching the level;
  offsets; nested `all`/`any`/`not` with unknown values; warm-up edges (SMA, crossings that
  need the previous bar, offsets, RSI under `not`).
- **Compiler**: deduplication, buffer depths, the overall warm-up for several shapes, every
  rejection rule with its location, the `eq` warning, independent per-instrument states,
  out-of-order bars, the ATR exit series, and all example specs compiling cleanly.
- **Property test**: random comparisons between prices and SMA/EMA with random offsets.
  Bar-by-bar evaluation must equal an independent calculation from vectorized indicator
  arrays, including where results are unknown.
