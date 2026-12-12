# Backtest engine

Code: `backend/app/engine/`.

| Module | Role |
|---|---|
| `backtest.py` | The event loop (`run_backtest`) |
| `runner.py` | StrategyRunner: the compiled spec, one evaluator state per instrument |
| `portfolio.py` | Cash, positions, realised/unrealised P&L, equity |
| `risk.py` | RiskManager: sizing, lot sizes, trading window, entry cut-off, trades per day, square-off, stop/target levels |
| `execution.py` | ExecutionSimulator: slippage, charges, intrabar stops/targets, gaps |
| `charges.py` + `app/core/charges.yaml` | Charges per fill, by profile |
| `models.py` | Orders, positions, trades, events, `BacktestResult` |
| `run.py` | The CLI |

```bash
cd backend
uv run python -m app.engine.run ../docs/examples/ema_crossover.json            # summary
uv run python -m app.engine.run ../docs/examples/ema_crossover.json --trades --events 20
uv run python -m app.engine.run spec.json --fill-mode signal_close             # optimistic, labelled
```

The CLI loads **split/bonus-adjusted** bars from the database. It starts early enough before
`start_date` for the compiled warm-up, and uses lot and tick sizes from `instruments`.

```python
from app.engine.backtest import run_backtest
result = run_backtest(spec, {"NSE:RELIANCE": bars}, {"NSE:RELIANCE": info})
result.trades            # Trade(entry/exit time & price, qty, side, charges, gross/net P&L, exit_reason, bars_held)
result.equity_curve      # DataFrame: ts, cash, positions_value, equity (one row per timestamp from start_date)
result.events            # event log: signal / fill / exit / skip / cancel / resize, with reasons
result.summary()         # final equity, return, max drawdown, trades, win rate, charges
```

## Order of events on each bar

Bars come from the `DataHandler`, in (time, instrument) order. For each bar:

1. **Overnight safety net (intraday only).** A position still open from an earlier day is
   closed at the previous bar's close. This only happens if the square-off bar was missing.
2. **Pending orders fill at this bar's open.** That is the default, `next_open`.
   - An intraday entry is **cancelled** if it would fill on a later day or at/after the
     square-off time.
   - An entry is cut down to fit the buying power, charges included, and cancelled if
     nothing fits.
3. **Intraday square-off.** On the first bar starting at or after `square_off_time`, the
   position is closed at that bar's open. No new entry signals are taken from then on.
4. **Protective exits within the bar.** See below.
5. **Indicators update, and rules are evaluated at the close.**
   - With a position: the side's exit rule, then the time exit.
   - When flat with nothing pending: entry rules, subject to the risk checks, then sizing.
   - The resulting order fills at the next bar's open. With `fill_mode="signal_close"` it
     fills at this bar's close instead. That option is labelled in every result as
     optimistic.
6. **Marking.** After each timestamp, the portfolio is valued at the closes and an equity
   row is recorded.

Bars before `start_date` only warm indicators up. Anything still open after the last bar is
closed at the last close (`end_of_data`), and an order still pending then is logged as
unfilled.

## Exit rules

| Situation | Fill |
|---|---|
| The bar **opens** at or beyond the stop (a gap) | the **open**, not the stop price |
| The bar opens at or beyond the target | the open |
| The low reaches the stop (long; the high for shorts) | the stop price |
| The high reaches the target (long; the low for shorts) | the target price |
| **Both stop and target touched in one bar** | **the stop.** We can't know which came first, so we assume the worse outcome. Logged. |
| A stop on the entry bar itself | checked as usual. The entry fills at the open, so the rest of the bar counts. |

- Stop, target and trail distances are measured from the **entry fill price**. ATR distances
  use the ATR of the **signal bar**, the last value known when the order was placed.
  `risk_reward` targets are `ratio ×` the stop distance.
- **Trailing stop.** Its reference is the best price of *completed* bars and the entry price;
  the current bar's high is never used, since it might have come after the low. The effective
  stop is the tighter of the fixed and trailing stops, and the exit reason names whichever
  applied.
- **Slippage** applies to every fill, including stops, targets and square-offs. It is either
  `pct` of the price or `ticks × tick_size`, always against the trade. Prices are not rounded
  to the tick.

## Sizing and risk

- **Sizes are estimated at the signal bar's close:** `fixed_quantity`, `fixed_capital`,
  `percent_equity` (of current equity), or `risk_percent` (equity × % ÷ stop distance).
  Quantities are then **rounded down to whole lots** (lot size from the instrument), so there
  are no fractional shares. A size under one lot skips the entry, and the skip is logged.
- **No leverage.** A new position's notional plus charges must fit in buying power: equity
  minus the gross notional of open positions. This applies to shorts too. Cash never goes
  negative.
- **Session rules** (intraday):
  - Signals count only for bars starting inside `trading_window` (start inclusive, end
    exclusive).
  - No entries are signalled on bars starting at or after `no_new_entries_after` or
    `square_off_time`.
  - `max_trades_per_day` counts entries **per instrument** per IST day.
- **One position per instrument.** If the long and short entry rules fire together, neither
  is taken, and this is logged. Several instruments share one portfolio and its capital.

## Charges

`app/core/charges.yaml` holds the profiles `none`, `zerodha_equity_delivery` and
`zerodha_equity_intraday`. Each covers brokerage (with a per-order cap), STT (buy and sell),
exchange transaction charges, the SEBI fee, GST (on brokerage + exchange + SEBI) and stamp
duty (buy). The delivery profile also has a DP charge per sell.

- Charges are computed per fill and not rounded.
- **Rates checked 2026-12-12** against Zerodha's charges page (NSE transaction charge 0.00307%).
  NSE circular NSE/FA/73061 could not be opened, so that rate isn't confirmed at the source.
  `tests/engine/test_charges_profiles.py` pins them to a hand-worked contract note, and
  `uv run python -m app.data.kite_charges_check` (Kite login needed) compares them with
  Kite's own calculator. Re-check after each Union Budget and NSE/SEBI fee circular.
- An unknown profile name is an error that lists the available names.
- A profile whose segment doesn't match the strategy's produces a warning.

## Tests (`backend/tests/engine/test_backtest_*.py`, `test_lookahead.py`, `test_run_cli.py`)

- **Hand-checked numbers:**
  - buy-and-hold: trade, P&L and the equity curve bar by bar;
  - the same with every delivery charge component worked out by hand;
  - a strategy that never trades: flat equity, zero charges;
  - slippage (pct and ticks), signal-close mode, warm-up before the start date.
- **Exits:** stop, target, same-bar stop and target, gap through the stop, gap through the
  target, stop on the entry bar, short-side mirror, trailing from completed bars only, the
  tighter of stop and trail, ATR stop from the signal bar, time exit, signal exit.
- **Intraday:** square-off at 15:15, an entry that would fill at square-off is cancelled, a
  missing square-off bar is still closed the same day, window / cut-off / max trades, and no
  position survives a day in either fill mode.
- **Sizing:** every sizing type with and without lot sizes, risk-percent, sizes under one lot
  skipped, buying-power cuts (with charges), shorts.
- **Look-ahead:** crash, spike or flatten every bar from k onward, for several k. Every trade,
  entry, equity row and event before k must stay identical, in both fill modes. Appending
  more data must not change the past either.
- All 5 example specs run on synthetic data, and the CLI is tested with a fake data loader.

## Not modelled yet

- Intraday (MIS) leverage, and margin for shorts beyond 1×.
- Partial fills, volume limits, circuit limits.
- Tick-size rounding of fill prices, and statutory rounding of charges.
