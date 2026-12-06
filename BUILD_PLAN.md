We are building a web platform for backtesting trading strategies, focused on Indian markets (NSE equities first, F&O later). Read BUILD_PLAN.md in this folder for the full plan and tech stack.

Users create strategies in three ways, and ALL of them produce the same JSON "strategy spec":
1. A no-code rule builder (dropdowns: indicator, comparison, value; entry/exit groups with AND/OR).
2. A visual node editor (React Flow) — another view of the same spec.
3. Natural-language input — an LLM converts English into the spec, and the user reviews it before running.
There is NO user-written code. The engine only ever executes validated specs.

Create a CLAUDE.md file at the repo root that captures, concisely:
- The product summary above.
- The tech stack table from BUILD_PLAN.md.
- The monorepo layout: /backend (FastAPI app, engine, workers), /frontend (Next.js), /docs, docker-compose.yml.
- Core principles:
  * The strategy spec (Pydantic models in backend/app/spec/) is the single source of truth. UI and AI must produce valid specs; the engine must reject invalid ones.
  * No look-ahead: at bar t a strategy may only see data up to and including bar t. Orders generated on bar t fill at bar t+1 open by default.
  * All fees/taxes (brokerage, STT, exchange charges, SEBI fee, GST, stamp duty) live in a config file, never hardcoded in logic, because rates change.
  * Every engine feature gets tests, including hand-checkable cases.
  * Keep modules small and typed; run ruff + mypy + pytest before declaring a step done.
- A "Progress" section listing Steps 1–13 from BUILD_PLAN.md with checkboxes, which you will update at the end of each step.

Do not write any application code yet. Just create CLAUDE.md, a .gitignore, and initialise git. Then summarise what you did.