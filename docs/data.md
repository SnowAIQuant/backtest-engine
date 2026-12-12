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
- **`CsvSource`**. Expects columns `date|datetime|timestamp|ts, open, high, low, close, volume`.
  Times are bar open times; times without a timezone are read as IST. Prices must be raw.
- **Kite** is what the app itself uses; see below. The two sources above are development tools,
  and what they store is replaced the first time the app uses that instrument.

```bash
cd backend
uv run python -m app.data.ingest --symbol RELIANCE.NS --timeframe 1d --start 2015-01-01
uv run python -m app.data.ingest --symbol ^NSEI --timeframe 1d --start 2016-12-06   # stored as NSE:NIFTY50
uv run python -m app.data.ingest --source csv --file bars.csv --symbol SBIN --timeframe 5m --start 2024-01-01
make ingest-sample        # NIFTY 50 + RELIANCE, HDFCBANK, ICICIBANK, INFY, TCS, daily, ~10 years
```

Ingest runs the quality checks, drops rows that would break the table constraints (with a
message), and upserts the rest. Re-running an ingest is safe: it overwrites the same rows.

## Prices from Kite (`app/data/market.py`)

Every stock and price in the app comes from Zerodha Kite, with the signed-in user's own login.
Nothing is downloaded by hand: charts, backtests and optimisations call `Market.ensure(...)`,
which fetches whatever isn't stored yet.

- **Stock list:** Kite's NSE instruments, refreshed once a day after 08:30 IST and kept in
  `instruments` (`kite_token` is null for anything Kite no longer lists). Bonds, treasury bills
  and test symbols are left out. `NIFTY 50` is `NSE:NIFTY50` in specs.
- **What is stored:** `price_coverage` has the first and last day held per instrument and
  timeframe. Daily history is always fetched whole (from 2000); intraday by the range needed.
  Parallel jobs wait for one download instead of repeating it (a Postgres advisory lock).
- **Adjusted prices:** per its forum, Kite's history is already adjusted for splits and bonuses
  (its API documentation doesn't say), so bars are stored as received with no
  `corporate_actions`. Kite rescales old prices after such an event, so each update re-reads the
  last 10 days; if they no longer match, the series is fetched again in full.
- **Unfinished bars** are never stored: a day counts from 16:00 IST. Charts add today's bars
  without saving them. Latest prices (`/market/quote`) are polled, not streamed.
- **Limits:** `KITE_REQUESTS_PER_SECOND` (3) per process, with retries.
- **Plan:** prices and quotes need Kite's paid Connect plan. The free Personal one only gives
  the stock list; the app then says so.
- **Licensing:** Kite data is licensed to you; check Zerodha's terms before showing it to others.

Not checked against real data yet: whether intraday candles are adjusted like daily ones. Compare
RELIANCE around its 1:1 bonus on 2024-10-28 once the plan is active.

### Connecting

After signing in, each user enters the API key and secret of their own Kite app (redirect URL
`http://localhost:3000/settings/kite`) and logs in on Kite's page. Kite ends logins around 06:00
IST; the keys are kept (`kite_accounts`), so connecting again is one click.

- **One email per Kite account.** A successful login links the Zerodha user ID and the API key to
  that user; unique constraints refuse a second one. Only a login claims them, so typing in
  someone else's key can't block its owner. "Remove Kite" in Settings frees both.
- The round trip carries a signed `state` (10 minutes, tied to the user), so a Kite login can't
  be attached to someone else's account.
- API secrets (database) and Kite tokens (Redis, gone when the login ends) are encrypted with a
  key derived from `JWT_SECRET`, and never returned to the browser or logged. Changing
  `JWT_SECRET` means entering the keys again.
- `docker compose exec api python -m app.data.kite_charges_check` compares our charges with
  Kite's calculator, using a login made in the app.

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
