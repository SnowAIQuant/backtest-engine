# Backtesting Engine

Web platform for backtesting trading strategies on Indian markets (NSE equities first, F&O later).

Users create strategies three ways, all producing the same JSON **strategy spec**:
1. No-code rule builder (indicator / comparison / value; entry/exit groups with AND/OR).
2. Visual node editor (React Flow) — another view of the same spec.
3. Natural language — an LLM converts English into a spec; the user reviews it before running.

There is **no user-written code**. The engine only executes validated specs.

## Monorepo layout

| Path | Contents |
|---|---|
| `backend/` | Python 3.12, uv, FastAPI. `app/{api,spec,data,indicators,engine,metrics,ai,workers,core}`, Alembic migrations, tests. `make install/lint/typecheck/test/dev/worker/migrate` |
| `frontend/` | Next.js (App Router, TS, Tailwind, shadcn/ui, ESLint, Prettier). Note: Next.js 16 — read `frontend/AGENTS.md` and `node_modules/next/dist/docs/` before writing Next code |
| `docs/` | Design docs |
| `docker-compose.yml` | db (TimescaleDB / Postgres 16), redis, api, worker (Celery), web. Config from `.env` (see `.env.example`) |

## Core principles

- The strategy spec (Pydantic models in `backend/app/spec/`) is the single source of truth. UI and AI must produce valid specs; the engine must reject invalid ones.
- No look-ahead: at bar t a strategy sees data up to and including bar t only. Orders generated on bar t fill at bar t+1 open by default.
- All fees/taxes (brokerage, STT, exchange charges, SEBI fee, GST, stamp duty) live in a config file, never hardcoded in logic.
- Every engine feature gets tests, including hand-checkable cases.
- Spec changes: regenerate the schema with `make schema` (a test fails if `docs/strategy-spec.schema.json` is stale); indicators are added only via the registry in `app/spec/indicators.py`.
- Market data: timestamps are UTC bar-open times (daily bar = 09:15 IST); `ohlcv` stores raw prices, adjust on read (`load_bars(adjusted=True)`); the engine reads bars only through `DataHandler`. DB tests use a separate `<db>_test` database and skip if Postgres is down.
- Indicators: every registry entry needs a vectorized fn + `Incremental` class (tests enforce equality); NaN = warming up/undefined; conditions on NaN are *unknown* (Kleene logic, `app/engine/logic.py`) and never fire.
- Keep modules small and typed; run ruff + mypy + pytest (and frontend lint/build) before declaring a step done.

## Progress

> The full 13-step plan and tech-stack table were not in `BUILD_PLAN.md` when Step 1 was done; add Steps 2–13 here from the plan.

- [x] Step 1 — Scaffold monorepo (backend, frontend, docker-compose, Alembic, CI) — verified: `docker compose up` healthy, /health OK, web 200, migration 0001 applied, worker runs tasks
- [x] Step 2 — Strategy spec (`backend/app/spec/`, `docs/strategy-spec.md`, schema + 5 examples in `docs/`) — awaiting user review
- [x] Step 3 — Market data layer (`backend/app/data/`, `docs/data.md`): tables + hypertable, NSE calendar, yfinance/CSV sources, adjustment, resampling, DataHandler, quality report; sample daily data for NIFTY50 + 5 stocks ingested
- [x] Step 4 — Indicator library (`backend/app/indicators/`, `docs/indicators.md`): 17 indicators, vectorized + incremental (tested equal), registry warm-ups, TA-Lib-validated; three-valued condition logic in `app/engine/logic.py`
