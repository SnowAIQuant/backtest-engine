# Optimisation and overfitting guards (`backend/app/optimise/`)

Tools for tuning a strategy's numbers without fooling yourself: a grid search, walk-forward
analysis, an out-of-sample holdout, and warnings when a result shouldn't be trusted.

## Parameters (`space.py`)

A `ParamRange` is `{label, paths, start, stop, step}`: every value `start, start+step, …,
≤ stop` (at most 50) is written at **every** path in `paths`. That's how one parameter
drives several places (the UI links identical indicator uses, e.g. `RSI(2) period` in entry
and exit). Whole values are written as ints, others as floats. `check_ranges` rejects paths
that aren't numbers or that two ranges share. Up to 4 ranges; the grid is their product.

Each combination is validated (`parse_strategy` + `compile_strategy`) when the plan is
made; combinations the spec rejects (period 0, a fast EMA ≥ slow …) are skipped and listed,
the rest run. `MAX_OPTIMISATION_TRIALS` (default 400) caps combinations × periods.

## Periods (`windows.py`)

The spec's `start_date … end_date` (calendar days, inclusive) is split:

1. **Holdout**: the last `holdout_percent` % (0–50) of days. Nothing touches it until the
   user asks (`POST /optimisations/{id}/holdout`), and then only the recommended values run.
2. **Optimisation period**: everything before it.
3. **Walk-forward** (optional) cuts the optimisation period into `windows` (1–12) in-sample /
   out-of-sample pairs. With in-sample share *p*, `oos = days // (p/(100-p) + windows)`,
   in-sample = the rest of the first stretch. Window *i*'s out-of-sample starts at
   `start + in_sample + i·oos`; its in-sample is the `in_sample` days just before
   (rolling) or everything from the start (anchored). Out-of-sample stretches tile forward
   without gaps or overlap, the last ends exactly at the optimisation end, each in-sample
   ends the day before its out-of-sample starts. Any period under 20 days is an error.

A grid search optimises over the whole optimisation period.

## Running (`app/workers/optimise_jobs.py`, `tasks.py`)

`POST /optimisations` plans every (combination × in-sample period) as an
`optimisation_trials` row and queues them as one Celery chord: trials run in parallel
(`optimise.trial`), then `optimise.finalize`:

- **grid**: best = highest objective (ties → more trades) + warnings;
- **walk-forward**: for each window, the best in-sample combination is backtested on the
  out-of-sample stretch; the curves are chained (each window's daily returns compounded from
  the initial capital) into one out-of-sample equity curve with its own stats. The
  recommended values are the last window's. *Efficiency* = mean OOS ÷ mean IS objective.

Objectives: `sharpe` (default), `cagr`, `total_return`, `calmar`. Undefined values (no
trades, flat equity) never win.

## No leakage

Every backtest (`evaluate.py`) gets a spec whose `start_date/end_date` is its own period, so
`load_inputs` reads bars only up to that end; `cut_after` drops anything later even if a
loader returns more, and the engine cuts at `end_date` again. Bars *before* the start are
used only for indicator warm-up (the past, so no leak). In-sample periods end before their
out-of-sample period; the holdout lies after everything. `tests/optimise/test_leakage.py`
spies on the database loader and on `run_backtest` through a real walk-forward via the API
and asserts that no in-sample trial sees a bar after its in-sample end, no backtest touches
the holdout until it's revealed, and the reveal does. `test_windows.py` checks the splits by
hand and with Hypothesis over thousands of configurations.

## Warnings (`robustness.py`)

| code | when |
|---|---|
| `low_trades` | the best (grid) or the total out-of-sample (walk-forward) has fewer than `MIN_TRADES_TO_TRUST` (30) trades |
| `isolated_peak` | best − median of its grid neighbours (Chebyshev distance 1) > the standard deviation of all results: a lone spike rather than a plateau. Walk-forward: count of windows where that happened |
| `edge` | the best value is at the end of a range with > 2 values: the optimum may lie outside |
| `oos_decay` | mean out-of-sample objective < half the in-sample one |
| `unstable` | a parameter's chosen value jumps across more than half its range between windows |
| `failed_trials`, `no_valid` | some / all backtests failed or had no defined objective |

## Holdout etiquette

The reveal is a one-way door: `holdout_status` goes `hidden → running → revealed`.
`earlier_reveals` counts previous reveals for the same strategy (any version), and the UI
says so, because once you've seen the holdout and changed the strategy, it's no longer
out of sample.

## Storage (migration 0005)

`optimisations` (owner, strategy version, kind, status/stage, `params` = request + periods +
skipped, `result` JSONB, holdout status/result/revealed_at) and `optimisation_trials`
(window −1 for grid, values, period, status, metrics JSONB, error). Deleting a strategy
cascades through its versions.
