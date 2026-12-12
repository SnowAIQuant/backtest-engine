# Market data layer

Code: `backend/app/data/`. Tables are created by Alembic migration `0002`.

## Tables

| Table | Contents |
|---|---|
| `instruments` | `exchange` (NSE/BSE), `symbol`, `segment` (`EQ`, `INDEX`; `FUT`/`OPT` later), `name`, `tick_size`, `lot_size`. Unique on (exchange, symbol). |
| `ohlcv` | **TimescaleDB hypertable** (90-day chunks on `ts`). PK (`instrument_id`, `timeframe`, `ts`). **Raw, unadjusted** prices. The database enforces prices > 0, high ≥ low and volume ≥ 0. |
| `corporate_actions` | `split` / `bonus` (`ratio_new` for every `ratio_old`) and `dividend` (`amount`), keyed by `ex_date`, with the `source` that reported them. |

## Time conventions

- Every `ts` is stored in **UTC** and is the bar's **open** time. Convert to Asia/Kolkata (IST) for display.
- A daily bar's `ts` is the **09:15 IST session open** of its trading date (03:45 UTC).
- Intraday bars sit on a grid anchored at 09:15 IST. The session is 09:15–15:30 IST (375 minutes).
- The trading calendar is `app/data/calendars/nse.csv`: weekday `holiday` rows, plus weekend
  `special_session` rows. Outside the file's `# coverage:` range, every weekday is assumed to
  be a trading day.

### Where the holiday list comes from

`scripts/build_nse_calendar.py` (`make calendar`) builds it from real trading history. A
weekday counts as a holiday when most of NIFTY 50 and five large stocks have no bar that day.
The 2025 rows match NSE's published list. Known limitations:
- Days with a Muhurat session show up as trading days.
- Weekend sessions missing from Yahoo, such as the 2020-02-01 Budget day, are not listed.

Check any new rows against NSE circulars.

## Sources

`DataSource` (`app/data/sources/base.py`) has one method: `fetch(FetchRequest) -> FetchResult`.
The result holds instrument info, raw bars and corporate actions. To add a broker or vendor
feed, implement it and wire it into `ingest.py`.

- **`YFinanceSource`** (for development only). Yahoo serves prices already adjusted for splits
  and bonuses, even with `auto_adjust=False`. The source reverses that using Yahoo's split
  list, so raw prices are stored. Yahoo reports bonuses as splits; the price effect is the same.
- **`KiteSource`** (Zerodha Kite Connect; needs a Kite Connect subscription and the optional
  `kite` extra: `uv sync --extra kite`, included in `make install`). Raw candles for NSE/BSE
  equities and indices, intervals 1m, 3m, 5m, 15m, 30m, 1h, 1d. Kite stamps candles at the bar
  open in IST (daily at 00:00, moved to 09:15 like every source). Long ranges are fetched in
  chunks Kite accepts (60 days of 1m, 100 of 3m/5m, 200 of 15m/30m, 400 of 1h, 2000 of 1d),
  at most `KITE_REQUESTS_PER_SECOND` (3) requests per second, retrying network errors with
  backoff. Symbols: `RELIANCE`, `BSE:SBIN`, `"NIFTY 50"` (stored as `NSE:NIFTY50`, the same
  key the Yahoo source uses, so the benchmark works with either). Kite has **no corporate
  actions**: add `--actions-from yahoo` to store Yahoo's split/dividend history (under the
  source `yfinance`, so later Kite ingests don't delete it).

  Login: put `KITE_API_KEY` and `KITE_API_SECRET` in `.env`, then once a day run
  `uv run python -m app.data.kite_login`. It prints the login URL; after logging in, paste the
  URL Kite redirects to. The token is written to `KITE_TOKEN_FILE`
  (`secrets/kite_token.json`, git-ignored, mode 600). Tokens reset around 06:00 IST; an
  expired one gives a clear error instead of a failed request. Zerodha requires the login to
  be done by a person, so it isn't automated.

  Licensing: Kite data is licensed to you; showing it to other users of a multi-user
  deployment may break Zerodha's terms.
- **`CsvSource`**. Expects columns `date|datetime|timestamp|ts, open, high, low, close, volume`.
  Times are bar open times; times without a timezone are read as IST. Prices must be raw.

```bash
cd backend
uv run python -m app.data.ingest --symbol RELIANCE.NS --timeframe 1d --start 2015-01-01
uv run python -m app.data.ingest --symbol ^NSEI --timeframe 1d --start 2016-12-06   # stored as NSE:NIFTY50
uv run python -m app.data.ingest --source csv --file bars.csv --symbol SBIN --timeframe 5m --start 2024-01-01
uv run python -m app.data.kite_login                  # Kite: once a day
uv run python -m app.data.ingest --source kite --symbol RELIANCE TCS "NIFTY 50" \
    --timeframe 1d --start 2010-01-01 --actions-from yahoo
uv run python -m app.data.ingest --source kite --symbol RELIANCE --timeframe 5m --start 2024-01-01
make ingest-sample        # NIFTY 50 + RELIANCE, HDFCBANK, ICICIBANK, INFY, TCS, daily, ~10 years
```

Ingest runs the quality checks, drops rows that would break the table constraints (with a
message), and upserts the rest. Re-running an ingest is safe: it overwrites the same rows.

## Adjusted prices

Raw bars are stored, and adjusted bars are computed on request:
`load_bars(..., adjusted=True)`. A split or bonus with ex-date D multiplies the prices of every
bar before D by its factor (split 5:1 → ×1/5; bonus 1:1 → ×1/2) and divides their volume by
the same factor. Dividends are recorded but do not adjust prices.

## Resampling

`resample_bars(bars, source, target)` builds higher timeframes from lower ones:
- open is the first bar's open, high the max, low the min, close the last bar's close, and
  volume the sum.
- Buckets are anchored at 09:15 IST, so 1h bars start at 09:15, 10:15, …, 15:15. The last one
  is 15 minutes long, which matches Indian broker charts.
- Buckets never span two days. Bars outside the session, or not on the source grid, are
  rejected rather than merged.
- `load_bars` resamples automatically when the requested timeframe isn't stored but a lower one
  is.

## DataHandler (engine feed)

`DataHandler({key: bars})` emits `Bar`s one at a time, in (timestamp, instrument) order.
`history(key, field, n)` and `latest(key)` only see bars that have **already been emitted**.
That includes another instrument's bar at the same timestamp, which stays hidden until it has
been emitted. The arrays it returns are read-only.

## Quality checks

`check_bars` / `python -m app.data.report [--symbol X] [--timeframe 1d] [--strict]`:

| Check | Severity |
|---|---|
| duplicate timestamps, unsorted bars | error |
| zero, negative or missing prices; high < low; open/close outside high–low; negative volume | error |
| timestamps off the session grid | error |
| bars on non-trading days | warning |
| gaps (missing expected bars, grouped into runs) | warning |
| close-to-close move > 30% with no split or bonus recorded | warning |

## Sample data

Daily bars from 2016-12-06 to 2026-12-04 for NSE:NIFTY50, RELIANCE, HDFCBANK, ICICIBANK, INFY
and TCS: 14,821 bars plus their corporate actions. The five stocks report no issues.
NIFTY 50 has 5 gaps where Yahoo's index data lacks days the stocks have (2018-01-01,
2019-01-01, two Muhurat sessions, and 2026-01-15).

## Not done yet

- **Compression policies** for old chunks: add them once intraday data makes them worthwhile.
- **Instrument master** (tick sizes per price band, ISINs).
- **Exchange-sourced corporate actions** to distinguish bonuses from splits.
