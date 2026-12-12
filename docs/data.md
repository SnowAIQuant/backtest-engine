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
- **`KiteSource`** (Zerodha Kite Connect; needs a Kite Connect subscription). NSE/BSE equities
  and indices at 1m, 3m, 5m, 15m, 30m, 1h and 1d. Long ranges are fetched in chunks Kite
  accepts, at most `KITE_REQUESTS_PER_SECOND` (3) requests per second, with retries. Today's
  bars are left out until 16:00 IST, so a half-finished day is never stored. `"NIFTY 50"` is
  stored as `NSE:NIFTY50`, the key the Yahoo source uses.

  **Kite's prices are already adjusted** for splits and bonuses (and, per its forum, rights
  issues, demergers and large dividends), and it has no corporate-action feed. The source
  reverses splits and bonuses with Yahoo's list and stores that list with the bars, so reading
  them adjusted gives back Kite's series. Each split is first checked against the prices around
  its date, because Kite can take days to apply one. If Yahoo can't be reached the symbol is
  skipped. Rights issues, demergers and large dividends stay in the stored prices.

  Licensing: Kite data is licensed to you; showing it to other users of a multi-user
  deployment may break Zerodha's terms.
- **`CsvSource`**. Expects columns `date|datetime|timestamp|ts, open, high, low, close, volume`.
  Times are bar open times; times without a timezone are read as IST. Prices must be raw.

```bash
cd backend
uv run python -m app.data.ingest --symbol RELIANCE.NS --timeframe 1d --start 2015-01-01
uv run python -m app.data.ingest --symbol ^NSEI --timeframe 1d --start 2016-12-06   # stored as NSE:NIFTY50
uv run python -m app.data.ingest --source csv --file bars.csv --symbol SBIN --timeframe 5m --start 2024-01-01
uv run python -m app.data.ingest --source kite --symbol RELIANCE "NIFTY 50" --timeframe 1d --start 2015-01-01
make ingest-sample        # NIFTY 50 + RELIANCE, HDFCBANK, ICICIBANK, INFY, TCS, daily, ~10 years
```

Ingest runs the quality checks, drops rows that would break the table constraints (with a
message), and upserts the rest. Re-running an ingest is safe: it overwrites the same rows.

## Connecting Kite in the app (`app/api/kite.py`, `app/workers/kite_jobs.py`)

Setup, once: in the Kite developer console set the app's redirect URL to
`http://localhost:3000/settings/kite`, put `KITE_API_KEY` and `KITE_API_SECRET` in `.env`, and run
`docker compose up -d`. Open the app at `localhost`, not `127.0.0.1`: the app's login is stored per
address. Then **Settings > Connect Kite** goes to Zerodha's login page and back, and **Download
prices** fetches history in the background. Kite ends logins around 06:00 IST.

- The round trip carries a signed `state` (10 minutes, tied to the user), so a Kite login can't
  be attached to someone else's account. It has its own JWT audience, so it isn't a login token.
- The Kite token is encrypted in Redis with a key derived from `JWT_SECRET` and
  `KITE_API_SECRET`, expires with the login, and is never returned to the browser or logged.
- One download runs at a time per server, because Kite's rate limit is per API key. A symbol
  that fails is reported and the others continue.
- A download goes back to the first stored bar even if a later start is chosen: Kite rescales old
  prices after some events, and a partial update would leave a jump.
- Command-line tools use this login too when there is no token file, e.g.
  `docker compose exec api python -m app.data.kite_charges_check`. The command-line login
  (`python -m app.data.kite_login`) still works.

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
