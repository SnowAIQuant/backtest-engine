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
| `backend/` | Python 3.12, uv, FastAPI. `app/{api,spec,data,indicators,engine,metrics,store,ai,workers,core}`, Alembic migrations, tests. `make install/lint/typecheck/test/dev/worker/migrate` |
| `frontend/` | Next.js (App Router, TS, Tailwind, shadcn/ui, ESLint, Prettier). Note: Next.js 16 — read `frontend/AGENTS.md` and `node_modules/next/dist/docs/` before writing Next code |
| `docs/` | Design docs |
| `docker-compose.yml` | db (TimescaleDB / Postgres 16), redis, api, worker (Celery), web. Config from `.env` (see `.env.example`) |

## Core principles

- The strategy spec (Pydantic models in `backend/app/spec/`) is the single source of truth. UI and AI must produce valid specs; the engine must reject invalid ones.
- No look-ahead: at bar t a strategy sees data up to and including bar t only. Orders generated on bar t fill at bar t+1 open by default.
- All fees/taxes (brokerage, STT, exchange charges, SEBI fee, GST, stamp duty) live in a config file, never hardcoded in logic.
- Every engine feature gets tests, including hand-checkable cases.
- Spec changes: regenerate the schema with `make schema` (a test fails if `docs/strategy-spec.schema.json` is stale); indicators are added only via the registry in `app/spec/indicators.py`.
- Market data: timestamps are UTC bar-open times (daily bar = 09:15 IST); always read with `load_bars(adjusted=True)` (applies `corporate_actions`, which only non-Kite bars have); the engine reads bars only through `DataHandler`. DB tests use a separate `<db>_test` database and skip if Postgres is down.
- Indicators: every registry entry needs a vectorized fn + `Incremental` class (tests enforce equality); NaN = warming up/undefined; conditions on NaN are *unknown* (Kleene logic, `app/engine/logic.py`) and never fire.
- Compiler: specs run only via `compile_strategy(spec).new_state()` (one state per instrument); operands must share a unit (`app/engine/units.py` — add a unit for every new indicator).
- Engine: fills default to next bar open (`signal_close` only as a labelled option); same-bar stop+target = stop; gaps fill at the open; trailing uses completed bars only; no leverage. Charge rates live only in `app/core/charges.yaml` (verified 2026-12-12; re-check with `python -m app.data.kite_charges_check`, keep `tests/engine/test_charges_profiles.py` in step). Any engine change must keep `tests/engine/test_lookahead.py` passing.
- Metrics: fractions not percent; computed on daily (IST) equity with the initial capital prepended; 252 days/year; risk-free rate only from settings (`RISK_FREE_RATE`); trade stats on net P&L.
- Accounts: anyone can sign up, and each user enters their own Kite API key + secret in the app (`kite_accounts`, secret encrypted; never in `.env`). A Zerodha account or API key is linked to one user only, claimed by a successful login and enforced by unique constraints. Changing `JWT_SECRET` makes saved keys unreadable. Passwords are reset with `python -m app.reset_password --email …`.
- API: users only see their own rows (404 for others'); saving a strategy appends a `strategy_versions` row, never updates one; the server sets `metadata.version`/`created_by`; runs go through `app/workers/jobs.execute_run` and always end `succeeded` or `failed` with a readable error; limits live in settings.
- Frontend: Node isn't installed on the host; run npm via `docker run ... node:24-alpine` (see `docs/frontend.md`). Regenerate the API client after any API change. Chart colors only from the `--viz-*` tokens. The rule builder edits the spec only through `lib/spec/path.ts` (no separate UI model), and the visual editor only through `lib/graph/convert.ts` (round trips must stay exact); after changing `docs/examples` run `npm run sync:templates`.
- AI: the model only proposes specs; every AI spec passes `validate_spec` server-side and is accepted by the user before it replaces anything; prompts are generated from code (no hand-copied registry); never log credentials. Two providers (`AI_PROVIDER`): Claude (`app/ai/client.py`) and any OpenAI-compatible local server (`app/ai/local.py`, same request/response shape so the repair loop is shared).
- Optimisation: only via `app/optimise` (ranges → plan → trials → finalize); every backtest's spec is cut to its own period and must never see later bars (`tests/optimise/test_leakage.py`); the holdout is evaluated only by `reveal_holdout`, on explicit request; robustness thresholds live in `robustness.py` + settings (`MIN_TRADES_TO_TRUST`).
- Kite is the only source of instruments and prices in the app: users connect after signing in (`KiteGate`, `app/api/kite.py`; token encrypted in Redis until ~06:00 IST, never returned or logged). Anything that reads prices first calls `Market.ensure` (`app/data/market.py`), which downloads what's missing and records it in `price_coverage`; never ask the user to download. Kite prices are ALREADY split/bonus-adjusted: they are stored as received, without `corporate_actions`. API tests seed covered instruments, so they need no Kite.
- Keep modules small and typed; run ruff + mypy + pytest (and frontend lint/build) before declaring a step done.

## Progress

> The full 13-step plan and tech-stack table were not in `BUILD_PLAN.md` when Step 1 was done; add Steps 2–13 here from the plan.

- [x] Step 1 — Scaffold monorepo (backend, frontend, docker-compose, Alembic, CI) — verified: `docker compose up` healthy, /health OK, web 200, migration 0001 applied, worker runs tasks
- [x] Step 2 — Strategy spec (`backend/app/spec/`, `docs/strategy-spec.md`, schema + 5 examples in `docs/`) — awaiting user review
- [x] Step 3 — Market data layer (`backend/app/data/`, `docs/data.md`): tables + hypertable, NSE calendar, yfinance/CSV sources, adjustment, resampling, DataHandler, quality report; sample daily data for NIFTY50 + 5 stocks ingested
- [x] Step 4 — Indicator library (`backend/app/indicators/`, `docs/indicators.md`): 17 indicators, vectorized + incremental (tested equal), registry warm-ups, TA-Lib-validated; three-valued condition logic in `app/engine/logic.py`
- [x] Step 5 — Strategy compiler (`backend/app/engine/compiler.py`, `evaluator.py`, `units.py`; `docs/compiler.md`): deduped indicators, buffer depths, overall warm-up, unit/constant checks at compile time, bar-by-bar evaluator
- [x] Step 6 — Event-driven backtest engine (`backend/app/engine/backtest.py` + portfolio/risk/execution/charges; `app/core/charges.yaml`; `docs/engine.md`; CLI `python -m app.engine.run spec.json`): next-open fills, intrabar stops (stop-first on ties, gaps fill at open), square-off, lots, charges, look-ahead tests
- [x] Step 7 — Metrics (`backend/app/metrics/`, `docs/metrics.md`): returns/CAGR/vol/Sharpe/Sortino/Calmar on daily equity, drawdowns, trade stats, time in market, NIFTY 50 benchmark with alpha/beta, monthly/yearly tables; `RISK_FREE_RATE` setting (default 6.5%); CLI prints them
- [x] Step 8 — API + async jobs (`app/api/`, `app/store/`, `app/workers/jobs.py`, migration 0003, `docs/api.md`): JWT email/password auth, strategy CRUD with immutable versions, `/strategies/validate` (path + message), `/spec/schema`, `/indicators`, `/instruments`, Celery backtests with progress, results (JSONB metrics + gzip JSON blobs), events, prices; limits (date range, bars, concurrency, timeout, lost jobs); real-worker test
- [x] Step 9 — Frontend foundation (`frontend/`, `docs/frontend.md`): login/signup, sidebar shell (Strategies, Backtests, Learn, Settings), typed client from OpenAPI (`make openapi` → `npm run gen:api`) via TanStack Query, strategies list/new (paste/upload JSON + validate)/detail (versions, edit, run), backtests list with polling status badges, results page (stat cards, equity vs benchmark + drawdown, price chart with trade markers, monthly heatmap, all metrics, sortable/filterable trades with CSV), light/dark mode, responsive
- [x] Step 10 — No-code rule builder (`frontend/src/components/builder/`, `src/lib/spec/`; `docs/frontend.md`): 7 form sections bound directly to spec JSON paths (no UI model), condition rows with price/indicator (params from `/indicators`)/number operands and N bars ago, AND/OR groups nested ≤3 with add/duplicate/move/negate/remove, live summary, debounced server validation with errors at their path, templates from `docs/examples`, save as version / run / version history with restore; `GET /charges-profiles`; Vitest round-trip tests (each example saves byte-identical JSON)
- [x] Step 11 — Visual node editor (`frontend/src/components/visual/`, `src/lib/graph/`; `docs/frontend.md`): React Flow v13 nodes (Price, Indicator, Number, Compare, AND/OR/NOT, Entry long/short, Exit, Settings) reusing the Rules fields; pure `specToGraph`/`graphToSpec` (byte-identical round trips, unknown nodes kept), dagre auto-layout on measured sizes, typed connection rules with inline reasons, undo/redo (buttons + keys), minimap, zoom; Rules ⇄ Visual ⇄ JSON tabs on one draft
- [x] Step 12 — Natural-language strategies (`backend/app/ai/`, `app/api/ai.py`, migration 0004, `frontend/src/components/ai/`; `docs/ai.md`): `POST /ai/strategy-from-text` (text + optional current spec) → Anthropic API (`ANTHROPIC_MODEL`, default `claude-opus-5-5`) answering via `submit_strategy` (spec schema as input schema) or `cannot_build`; system prompt generated from the registry/operators/charges profiles/platform defaults and cached; full `validate_spec` with up to 2 repair turns; explanation + path-tagged assumptions + unsupported parts; per-user hourly/daily limits and `ai_requests` log; mocked-API tests. UI: "Describe your strategy" box, read-only review in the rule builder with assumptions highlighted, Accept/Discard, follow-ups refine the draft or proposal. Not yet tried against the live API (no key configured)
- [x] Step 13 — Overfitting guards (`backend/app/optimise/`, `app/workers/optimise_jobs.py`, `app/api/optimisations.py`, migration 0005, `frontend/src/components/optimise/`; `docs/optimisation.md`): parameter ranges over spec paths (linked uses), grid search as a Celery chord of parallel trials, walk-forward (rolling/anchored) with a combined out-of-sample equity curve and efficiency, holdout of the last X% revealed only on request (earlier reveals counted), warnings for isolated peaks/low trades/edge/OOS decay/unstable picks; window-splitting (hand + Hypothesis) and leakage tests; UI form, heatmap, trials table, windows table, holdout card
