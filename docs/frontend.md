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
| `/strategies/[id]` | Rules / Visual / JSON editors on the latest version: save as a new version, run (saving first if changed), version history (open an old version, or restore it as a new one), delete, the strategy's runs |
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

## Visual editor (`src/components/visual/`, `src/lib/graph/`)

The strategy page has three tabs on one draft: **Rules**, **Visual** (React Flow,
`@xyflow/react` v13) and **JSON**.

- **Nodes:** Price, Indicator (param fields from the registry), Number, Compare (operator),
  Logic (AND / OR / NOT), Entry long, Entry short, Exit (long / short inputs), and Settings
  (name, stops/targets, sizing, session; instruments and backtest dates are edited in Rules).
  Edges carry values from operands into Compare, and true/false from Compare and Logic into
  Logic and the entry/exit nodes. A value may feed several comparisons; it is written into
  each place in the spec.
- **Conversion** (`lib/graph/convert.ts`, pure): `specToGraph(spec)` and `graphToSpec(graph)`.
  Each node keeps its spec fragment with its child slots set to null, and children come from
  edges, so `graphToSpec(specToGraph(spec)).spec` is the same JSON text for any input,
  including unknown nodes (shown as JSON nodes) and odd key order. `graphToSpec` always
  produces a spec, plus structural problems (missing inputs, loops, unconnected nodes) and
  which node owns each spec path, used to put server errors on the right node.
- **Layout:** dagre, left to right (operands → Compare → Logic → entry/exit, Settings on the
  right). A graph built from a spec is laid out again once React Flow has measured the nodes;
  "Tidy" re-runs it.
- **Connections** (`lib/graph/connect.ts`): a value can't go into a condition input or the
  reverse; no loops, no self-links, NOT takes one input. A rejected drag shows why above the
  canvas. Connecting to a used input replaces it; Logic nodes grow a free input and renumber
  after a removal.
- **Undo/redo** (`lib/graph/history.ts`): buttons and Ctrl/Cmd+Z, Ctrl/Cmd+Shift+Z, Ctrl/Cmd+Y.
  Typing into one field merges into one step; drags are one step. Plus minimap, zoom
  controls, and Backspace/Delete to remove (entry/exit/settings can't be deleted).
- **Switching tabs** never loses data. The Visual tab keeps its graph (positions, unconnected
  nodes, undo history) while the spec is still the one it produced. After an edit in Rules or
  JSON it rebuilds the graph from the spec. Unconnected nodes aren't part of the spec, so they
  don't survive that (the canvas warns about them).

**Tests:** `lib/graph/convert.test.ts` covers round trips of every example and odd shapes,
node structure, layout order, fan-out, missing inputs, adding and removing rules, Logic
renumbering, AND→NOT, error ownership, connection rules and undo/redo. The builder tests
switch Rules → Visual → JSON → Rules for every example and save identical JSON, edit a node
and check Rules and undo/redo, and check that server errors appear on the right node. React
Flow runs in jsdom with the stubs in `src/test/setup.ts`.

## Describe your strategy (`src/components/ai/`)

A **Describe your strategy** box sits above the editors on the strategy pages, and above the
templates on the new-strategy page. It posts to `/ai/strategy-from-text` (see [ai.md](ai.md)).

**Follow-ups.** "Change this strategy" (the default when there is one) sends the current
draft as `current_spec`, so follow-ups like "add a 2% stop-loss" edit it. While a proposal is
open, the box refines the proposal instead. "Start over" sends no spec.

**The review state** (`review.tsx`):

- The proposal is shown read-only in the rule builder, inside a disabled `<fieldset>`.
- Above it are the explanation and a **Changes** list (summary lines before → after).
- **Assumptions** are highlighted, numbered, in amber. Each one is also outlined on the
  field or section it concerns (`data-ai-assumption`, via `findAt` in `lib/spec/dom.ts`;
  sections carry `data-path` for their top-level key), and clicking one scrolls there.
- Parts that couldn't be expressed are listed in red, plus any warnings.
- Saving and running are disabled, and the side summary shows the proposal, until the user
  picks **Accept** (replaces the draft, still unsaved) or **Discard**.
- An "unsupported" answer only shows its reason in the box.

Nothing is saved or run automatically.

**Tests:** `src/components/ai/ai.test.tsx` (the fake API's `fakeApi.ai`) covers:

- a follow-up sends the draft and shows review, changes and highlights;
- nothing can be saved during review, and Accept applies the proposal;
- Discard keeps the draft;
- refining sends the proposal, and Start over sends no spec;
- unsupported answers and errors;
- a from-scratch proposal on a new strategy.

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

## Optimisation (`src/components/optimise/`, `src/lib/optimise/`)

- **`/strategies/[id]/optimise`** (button on the strategy page): `candidateParams(spec)` lists
  every number that can vary: indicator params (identical indicator uses linked into one
  parameter with several paths), constants in rules, exit distances, time exit. Tick up to 4,
  edit from/to/step (default ≈ ±50% in 5 steps), choose grid or walk-forward (windows,
  in-sample %, anchored), objective and holdout %. The holdout dates and the backtest count
  are shown live, using the same arithmetic as the server. Earlier optimisations are
  listed below.
- **`/optimisations/[id]`** polls until done, then shows the warnings (isolated peak, low
  trades, edge, decay, unstable), the best/recommended values, for walk-forward the combined
  out-of-sample curve and a per-window table (▲ = isolated peak), a two-parameter heatmap
  (choose the axes when there are more; each cell is the best over the others; diverging
  `--viz-pos/neg-*` scaled to the largest |value|; best ringed; `*` = too few trades), a
  sortable table of all combinations, and the holdout card (hidden → confirm → reveal, with
  a note if this strategy's holdout was revealed before).
- Tests: `src/lib/optimise/params.test.ts`, `src/components/optimise/optimise.test.tsx`
  (`fakeApi.routes` in `src/test/setup.ts` scripts any endpoint).

## Zerodha Kite and stocks (`src/components/kite/`, `src/components/stocks/`)

- `KiteGate` (in the app shell) shows a connect prompt instead of every page except Settings and
  Learn until Kite is connected. If the login ends while a page is open, the page stays under a
  notice and connecting opens a new tab, so unsaved work isn't lost. Any 409 re-checks the login.
- The first time, the prompt asks for the user's own API key and secret (`KiteKeysForm`); after
  that it's one button.
- Kite returns to `/settings/kite` (`KiteReturn`), which posts the one-time token once and goes
  back to where the user was.
- `/stocks` lists and searches everything on Kite; `/stocks/[symbol]` has the price history
  (candles and volume) and the latest price, polled every 2 seconds while the market is open.
  `lib/live-bar.ts` puts that price into the newest candle. "Create a strategy" opens
  `/strategies/new?symbol=`, where templates then use that stock.
- Tests: `kite.test.tsx`, `live-bar.test.ts`.

## Theme and colors

- Light, dark or system (`src/lib/theme.ts`); an inline script sets the class before paint.
- Chart colors are CSS variables in `src/app/globals.css` (`--viz-*`), read by
  `useVizColors()`, with separate values for light and dark: series 1/2 (strategy, benchmark),
  up/down candles (blue/red), the diverging heatmap steps, grid, axis and text.
- Profit/loss text uses `--viz-gain`/`--viz-loss` and always carries a sign; status badges pair
  an icon with a label.
- Charts are created in a callback ref (`src/hooks/use-chart.ts`). Effect cleanups check
  `isRemoved(chart)` because React removes the chart before running them on unmount.
