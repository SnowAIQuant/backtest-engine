# Frontend

Code: `frontend/` (Next.js 16 App Router, React 19, TypeScript, Tailwind 4, shadcn/ui on Base UI,
TanStack Query, Lightweight Charts). Read `frontend/AGENTS.md` before writing Next code.

## Running

```bash
docker compose up -d            # web on :3000, api on :8000 (NEXT_PUBLIC_API_URL)
```

Node is not required on the host. Run npm through the Node image, for example:

```bash
docker run --rm -u $(id -u):$(id -g) -e HOME=/tmp -v $PWD:/repo -w /repo/frontend node:24-alpine npm run lint
```

Checks (also run in CI): `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm test`
(Vitest + Testing Library, jsdom), `npm run build`.

## API client

The client is typed from the backend's OpenAPI document, so a backend change shows up as a
type error in the frontend.

```bash
cd backend && make openapi        # writes docs/openapi.json (a test fails if it is stale)
cd frontend && npm run gen:api    # writes src/lib/api/schema.d.ts
```

- `src/lib/api/client.ts`: `openapi-fetch` client with the bearer token; a 401 clears the
  session. `call()` turns error bodies into `ApiError` (FastAPI `detail`, or validation problems).
- `src/lib/queries.ts`: every query and mutation (TanStack Query). Run lists poll every 1.5 s
  while a run is queued or running, and a run page polls every 1 s until it finishes.
- `src/lib/auth.ts`: the token and email live in `localStorage`. Pages under `(app)` are
  client-rendered behind the shell, which redirects to `/login` without a token.

## Pages

| Route | Contents |
|---|---|
| `/login`, `/signup` | Email + password |
| `/strategies` | Your strategies, latest version, last change |
| `/strategies/new` | Templates gallery (the `docs/examples` specs + a blank strategy) or upload a `.json`, then the rule builder; create, or save & run |
| `/strategies/[id]` | The rule builder on the latest version: save as a new version, run (saving first if changed), version history (open an old version, or restore it as a new one), delete, the strategy's runs |
| `/backtests` | All runs with status badges (icon + label), live progress |
| `/backtests/[id]` | Progress or failure, then results: stat cards, equity vs benchmark with drawdown, price chart with trade markers, monthly heatmap, all metrics, trades table |
| `/learn`, `/settings` | Placeholder; theme and account |

## Rule builder (`src/components/builder/`, `src/lib/spec/`)

**The builder has no UI model of its own.** Its state is the spec JSON. Every control is bound
to a JSON path, and an edit replaces just that value with `setIn` / `insertIn` / `moveIn`
(`lib/spec/path.ts`), so untouched values keep their content and key order. The Builder and
JSON tabs are two views of the same object. A number field writes a number when the text
parses; otherwise it writes the text as typed, so the server reports the problem at that field.

- **Sections:** name/description, then 1 instruments & timeframe (search `/instruments`, or
  Enter to add `NSE:SYMBOL`), 2 entry, 3 exit, 4 stops/targets (stop, target incl. R, trailing,
  time exit, square-off for intraday), 5 sizing, 6 session (intraday), 7 backtest settings
  (charges from `GET /charges-profiles`).
- **Conditions:** a row is `[operand] [operator] [operand]`. An operand is a price field, an
  indicator (params, `source` and `output` come from `GET /indicators`), or a number; price
  and indicator operands have "N bars ago" (`offset`). Groups toggle ALL (AND) / ANY (OR) and
  nest at most 3 deep in the UI (the spec allows 8; deeper specs still display). Rows can be
  added, duplicated, moved, negated (`not`), wrapped in a group, ungrouped and removed. A
  group keeps at least one row.
- **Summary:** `lib/spec/summary.ts`, e.g. "Buy when RSI(14) crosses below 30 AND Close is
  above SMA(200)".
- **Validation:** the draft is posted to `/strategies/validate` 500 ms after the last change.
  Each problem appears under the control at its exact `path`, and in the side list, where a
  click scrolls to the field (or its nearest shown ancestor).
- **Templates:** `src/lib/spec/templates/*.json` are byte-for-byte copies of `docs/examples`
  (the Docker build context is `frontend/`). After changing an example run
  `npm run sync:templates`; a test fails if the copies are stale.
- **Versions:** saving PUTs the spec, which appends a version (an unchanged spec adds none).
  "Open" loads an old version as the draft; "Restore" saves it again as the newest version.
- Field ids are prefixed per builder (`useId`), because Next keeps a hidden copy of a
  previously visited page mounted.

**Tests** (`*.test.ts(x)`): every template loads, saves unchanged and yields byte-identical
JSON; edits (a number, AND/OR, offset, indicator swap, add/duplicate/move/remove/negate,
grow into a group) change exactly the edited values; nesting stops at 3; server problems
show next to their field; path helpers; the summary text; the template copies. The API is
faked in `src/test/setup.ts` (`src/test/indicators.json` is the registry as `/indicators`
returns it).

## Results page

- **Stat cards:** total return, CAGR, Sharpe, max drawdown, win rate, trades, each with context
  (benchmark, Sortino and risk-free rate, drawdown length, profit factor, average hold).
- **Equity:** strategy and benchmark on one axis (same starting capital), with a drawdown chart
  below. The two charts share a visible range; the legend shows the hovered day.
- **Price and trades:** adjusted candles for one instrument. Arrows mark entries, circles exits;
  hovering near a marker shows the trade (snaps within ~6 px). Daily bars use IST dates;
  intraday bars are shifted to IST wall-clock time.
- **Monthly returns:** diverging heatmap (blue gain, red loss, gray near zero) with steps at
  ±0.5/2/5/10% and the value in every cell; the Year column compounds the months.
- **Trades:** sortable, filterable (search, instrument, side, wins/losses, exit reason), CSV
  export of the filtered rows (cells starting with `= + - @` are escaped).

## Theme and colors

- Light, dark or system (`src/lib/theme.ts`); an inline script sets the class before paint.
- Chart colors are CSS variables in `src/app/globals.css` (`--viz-*`), read by
  `useVizColors()`, with separate values for light and dark: series 1/2 (strategy, benchmark),
  up/down candles (blue/red), the diverging heatmap steps, grid, axis and text.
- Profit/loss text uses `--viz-gain`/`--viz-loss` and always carries a sign; status badges pair
  an icon with a label.
- Charts are created in a callback ref (`src/hooks/use-chart.ts`). Effect cleanups check
  `isRemoved(chart)` because React removes the chart before running them on unmount.
