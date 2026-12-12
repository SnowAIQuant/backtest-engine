# API

FastAPI app: `backend/app/main.py`, routers in `backend/app/api/`. Interactive docs are at
`http://localhost:8000/docs`; the OpenAPI schema at `/openapi.json` generates the frontend client.

## Auth

Email + password. Passwords are hashed with bcrypt; logins return a **JWT** (HS256, 24 h) to
send as `Authorization: Bearer <token>`. Everything except `/health`, `/auth/*`,
`/spec/schema`, `/indicators`, and `/charges-profiles` needs a token. Users only ever see their own
strategies and backtests: someone else's id answers 404, not 403.

`JWT_SECRET` must be set outside development (the API refuses to start otherwise).

| Endpoint | |
|---|---|
| `POST /auth/signup` `{email, password}` | 201 → `{access_token, user}`; 409 if the email exists. Password 8–72 bytes. |
| `POST /auth/login` | → `{access_token, user}`; 401 on a wrong email or password |
| `GET /auth/me` | the signed-in user |

## Strategies

| Endpoint | |
|---|---|
| `GET /strategies` | your strategies, most recently saved first |
| `POST /strategies` `{spec}` | create; version 1 |
| `GET /strategies/{id}` | with the latest spec |
| `PUT /strategies/{id}` `{spec}` | **save = a new version** (unless the spec is unchanged) |
| `DELETE /strategies/{id}` | deletes its versions and backtests too |
| `GET /strategies/{id}/versions`, `GET …/versions/{n}` | history; versions are immutable |
| `POST /strategies/validate` `{spec}` | check without saving |

- The server sets `metadata.version` (the version number) and `metadata.created_by`
  (`user-<id>`).
- Strategy name and description are copied from `metadata`.
- An invalid spec is rejected with 422 and the same shape as `/validate`.

**Validation** covers four things, and each problem has a JSON path into the spec:
- the schema;
- the compiler rules (units, constants, …);
- that the charges profile exists;
- that every instrument has market data.

```json
{ "valid": false,
  "errors":   [ { "path": ["entry","long","conditions",0], "location": "entry.long.conditions[0]",
                  "message": "cannot compare a volume with a price" } ],
  "warnings": [ { "path": ["backtest","charges_profile"], "location": "backtest.charges_profile",
                  "message": "profile 'zerodha_equity_intraday' is for equity_intraday, …" } ] }
```

## Reference data (no login)

| Endpoint | |
|---|---|
| `GET /spec/schema` | JSON Schema of the spec, with `x-indicator-registry` |
| `GET /indicators` | name, description, params (type/default/min/max), outputs, source, intraday-only, warm-up formula |
| `GET /charges-profiles` | Names, descriptions and segments of the charges profiles (no rates) |

## Backtests (async jobs)

```
POST /backtests {strategy_id, version?, fill_mode?, benchmark?}   → 202 {id, status: "queued", …}
GET  /backtests/{id}                                              → status, progress 0..1, stage, error, summary
GET  /backtests/{id}/results                                      → metrics, equity, trades (409 until succeeded)
GET  /backtests/{id}/events?kind=&instrument=&limit=&offset=      → the engine's event log
GET  /backtests/{id}/prices?instrument=NSE:X                      → adjusted OHLCV for charts
GET  /backtests?strategy_id=&limit=&offset=                       → your runs, newest first
```

- **Defaults:** `version` is the latest; `fill_mode` is `next_open` (or `signal_close`);
  `benchmark` is `"NSE:NIFTY50"` (`null` for none).
- **Status** goes `queued → running → succeeded | failed`. While running, `stage` and
  `progress` update about twice a second.
- **Results:**
  - `metrics` has every number from `docs/metrics.md` as fractions, plus monthly returns
    (`years × months`), warnings and exit-reason counts.
  - `equity.bars` is the per-bar curve, with epoch-second timestamps.
  - `equity.daily` holds date, equity, drawdown and the benchmark, all starting from the
    initial capital.
  - `trades` carry IST timestamps.

### How a job runs

1. **The API** checks the limits, stores a `backtest_runs` row and queues a Celery task
   (`backtests.run`). If Redis is down the run is marked failed and the API answers 503.
2. **The worker** (`app/workers/jobs.py`) does the work:
   - loads adjusted bars with warm-up, plus the benchmark;
   - runs the engine with a progress callback;
   - computes the metrics;
   - stores `backtest_results`.
3. **Every failure ends as `failed` with a readable `error`**, e.g. "no bars in the requested
   period", "timed out after 300 s", or a compile error. Unexpected crashes are logged with a
   traceback.

### Limits (settings / env)

| Setting | Default | Checked |
|---|---|---|
| `MAX_RANGE_DAYS_DAILY` / `MAX_RANGE_DAYS_INTRADAY` | 7320 / 732 days | at `POST` (422) |
| `MAX_BARS_PER_RUN` (all instruments, warm-up included) | 1,000,000 | estimated at `POST` (422), exact in the worker |
| `MAX_CONCURRENT_JOBS_PER_USER` (queued + running) | 2 | at `POST` (429) |
| `JOB_TIMEOUT_SECONDS` | 300 | in the worker; Celery's soft/hard time limits back it up |

**Lost jobs:** a run still `running` a minute after the timeout, or `queued` for over an hour,
is marked failed ("the job was lost"). This happens whenever that user's runs are read or
created, so a crashed worker can't hold someone's slots forever.

## Storage (migration 0003)

| Table | Contents |
|---|---|
| `users` | email (lower-case, unique), bcrypt hash |
| `strategies` | owner, name, description, latest version |
| `strategy_versions` | `(strategy_id, version)` unique; the **spec as JSONB**. Rows are never updated. |
| `backtest_runs` | owner, version, status, progress, stage, params (fill mode, benchmark), error, Celery task id, created/started/finished times |
| `backtest_results` | `summary` and `metrics` as **JSONB** (queryable); trades, equity curve and events as **gzip-compressed JSON** (`bytea`). A 7-year, 2-stock daily run is about 245 KB uncompressed. |

## Tests (`backend/tests/api/`)

Run against the `<db>_test` database with synthetic market data:
- auth: hashing, signup/login, duplicates, bad/forged/expired tokens;
- strategy CRUD and versioning;
- validation paths;
- ownership isolation;
- reference endpoints;
- results, events and prices;
- every limit, timeout and stale-run expiry, and enqueue failure;
- **a real Celery worker** started in-process on its own Redis queue, running a job end to
  end. It is skipped if Redis is down.

## AI

`POST /ai/strategy-from-text`: `{text, current_spec?}` → a validated spec proposal with an
explanation, assumptions (by spec path) and unsupported parts. It never saves or runs
anything. It is rate-limited per user, and every request is logged in `ai_requests`. Details:
[ai.md](ai.md).


## Optimisations

See `docs/optimisation.md` for the method.

| Method | Path | |
|---|---|---|
| POST | `/optimisations` | `{strategy_id, version?, ranges[1-4]: {label, paths, start, stop, step}, objective, fill_mode, holdout_percent 0-50, walk_forward?: {windows, in_sample_percent, anchored}}` → 202 `OptimisationOut`. 422: bad ranges/periods or over `MAX_OPTIMISATION_TRIALS`; 429: one already running (`MAX_CONCURRENT_OPTIMISATIONS_PER_USER`); 503: broker down |
| GET | `/optimisations?strategy_id=` | newest first |
| GET | `/optimisations/{id}` | status, progress, `periods`, `skipped`, `result` (best, warnings, windows, out_of_sample, out_of_sample_equity, efficiency), `min_trades`, `holdout` (result only once revealed) |
| GET | `/optimisations/{id}/trials?window=` | every backtest with its values and metrics |
| POST | `/optimisations/{id}/holdout` | reveal: backtest the recommended values on the holdout (409 if not finished or no holdout; repeat calls are no-ops) |
| DELETE | `/optimisations/{id}` | 204 |

Other users' optimisations are 404. Tests: `tests/api/test_optimisations.py`,
`tests/optimise/`.

## Kite

See `docs/data.md`. All need a signed-in user; each user has their own Kite login.

| Method | Path | |
|---|---|---|
| GET | `/kite/status` | `has_keys`, `connected`, `kite_user` (the linked Zerodha account), `expires_at` |
| PUT | `/kite/keys` | `{api_key, api_secret}`, the user's own. 409: the key is linked to another user |
| DELETE | `/kite/keys` | forget the keys and free the Kite account |
| POST | `/kite/login-url` | Kite's login page, with a signed `state`. 409 if no keys are saved |
| POST | `/kite/session` | `{request_token, state}` from the return URL. 400: wrong or expired state; 409: this Kite account is linked to another user; 502: Kite refused |
| DELETE | `/kite/session` | log out of Kite; the keys and link stay |

Everything below, and starting a backtest, optimisation or holdout, answers **409** until Kite is
connected, 403 if the Kite plan has no market data, and 502 if Kite can't be reached.
`instrument` is `NSE:SYMBOL`.

| Method | Path | |
|---|---|---|
| GET | `/instruments?q=&segment=EQ\|INDEX&limit=&offset=` | search Kite's list: `{total, items}` |
| GET | `/market/instrument?instrument=` | one entry of that list |
| GET | `/market/prices?instrument=&timeframe=1d` | history up to now, downloading what's missing |
| GET | `/market/quote?instrument=` | latest price, today's range, previous close, `market_open` |
