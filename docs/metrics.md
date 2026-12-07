# Metrics

Code: `backend/app/metrics/`.

```python
from app.metrics import compute_metrics
m = compute_metrics(result, nifty_bars)        # benchmark bars optional
m.cagr, m.sharpe, m.drawdown.max_drawdown_pct, m.trades.profit_factor, m.benchmark.beta
m.monthly_returns                              # DataFrame: years x Jan..Dec + Year
m.as_dict()                                    # JSON-friendly scalars
```

The CLI prints them all:

```bash
uv run python -m app.engine.run ../docs/examples/ema_crossover.json --monthly
uv run python -m app.engine.run spec.json --benchmark none --risk-free 0.07
```

| Module | Contents |
|---|---|
| `returns.py` | daily equity, total return, CAGR, volatility, Sharpe, Sortino, Calmar |
| `drawdown.py` | drawdown series, max drawdown (% and ₹), peak / trough / recovery, longest duration |
| `trades.py` | count, win rate, average win/loss, profit factor, expectancy, streaks, holding time, charges |
| `exposure.py` | time in market |
| `benchmark.py` | buy-and-hold benchmark on the same days; alpha, beta, correlation |
| `periods.py` | monthly and yearly return tables |
| `report.py` | `compute_metrics` → `Metrics` |
| `text.py` | plain-text rendering for the CLI |

## Conventions

- **Fractions, not percent.** `0.12` means 12%. `None` means undefined (e.g. Sharpe with zero
  volatility, profit factor with no trades).
- **Daily returns, whatever the bar size.** Equity is reduced to one value per IST trading
  day (its last bar). The initial capital is placed on the day before the first bar, so the
  first day's return counts. 5-minute and daily strategies are measured the same way.
- **Annualisation:** 252 trading days (`TRADING_DAYS_PER_YEAR`). CAGR uses calendar time:
  `(final / initial) ^ (365.25 / days) − 1`.
- **Risk-free rate:** `RISK_FREE_RATE` in settings (`.env`), default **0.065**, roughly the
  91-day T-bill yield in 2024–25. Review it periodically. It is converted to a daily rate that
  compounds to the annual one: `(1 + rf)^(1/252) − 1`.

## Definitions

| Metric | Definition |
|---|---|
| Total return | final equity / initial capital − 1 |
| Volatility | sample std (ddof 1) of daily returns × √252 |
| Sharpe | mean(daily return − daily rf) / std(daily return) × √252 |
| Sortino | mean(daily excess) / downside deviation × √252. Downside deviation = √(mean over *all* days of min(excess, 0)²), target = rf |
| Calmar | CAGR / \|max drawdown %\| |
| Drawdown | equity / running peak − 1 (daily) |
| Max drawdown | the most negative drawdown (%), and separately the largest ₹ fall from a peak. These can come from different episodes. |
| Drawdown duration | longest stretch from a peak until equity is back at or above it (or to the end, if not yet), in calendar days and trading days |
| Win rate | trades with net P&L > 0 / all trades. P&L of exactly 0 is neither a win nor a loss. |
| Average win / loss | mean net P&L of winners / of losers (losses negative) |
| Profit factor | gross profit / gross loss on net P&L; `inf` with no losing trades |
| Expectancy | mean net P&L per trade (₹) |
| Streaks | longest runs of wins / losses, in exit-time order |
| Holding time | mean (exit time − entry time); also mean bars held |
| Charges | sum of entry and exit charges |
| Time in market | share of equity-curve bars with at least one position open at any point during the bar (entry bar to exit bar inclusive; overlapping positions count once) |

All trade metrics use **net** P&L, after charges.

## Benchmark

The default is **NIFTY 50 buy-and-hold** (`NSE:NIFTY50`, adjusted daily bars).

- It starts from the same capital, priced at the benchmark's last close *before* the
  strategy's first day (or that day's open if there is none), and is valued at each day's
  close.
- Days the benchmark lacks are carried forward.
- `excess_return` is strategy total return − benchmark total return.
- **Alpha and beta** come from a regression of daily *excess* returns
  (strategy − rf on benchmark − rf): `beta = cov / var(benchmark)`, and
  `alpha = (mean(s) − beta × mean(b)) × 252`, i.e. annualised Jensen's alpha. Correlation is
  reported too.
- If the benchmark isn't in the database, the CLI warns and prints everything else.

## Return tables

- Each month's return runs from the previous month's last equity (the first month from the
  initial capital) to this month's last equity, and likewise for years.
- `Year` compounds the months. Months with no data are blank (NaN).

## Tests (`backend/tests/metrics/`)

Every metric is checked on short series worked out by hand:
- CAGR over exactly 4 × 365.25 days;
- sample volatility, Sharpe with and without a risk-free rate, Sortino;
- drawdown % vs ₹ coming from different episodes, and unrecovered drawdowns;
- a 7-trade set with a zero-P&L trade and a short;
- streaks in exit order;
- overlapping positions for exposure;
- beta 2 / alpha 0 for a 2× strategy, and constant daily edge = alpha;
- benchmark forward-fill and base price;
- monthly and yearly tables, including a skipped month;
- an end-to-end run, and the risk-free rate read from the environment.
