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

Checks (also run in CI): `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run build`.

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
| `/strategies/new` | Paste or upload a spec JSON, load an example, validate (problems listed by path), create |
| `/strategies/[id]` | Spec facts and JSON per version, edit JSON (saves a new version), delete, run a backtest (version, fill mode, benchmark), the strategy's runs |
| `/backtests` | All runs with status badges (icon + label), live progress |
| `/backtests/[id]` | Progress or failure, then results: stat cards, equity vs benchmark with drawdown, price chart with trade markers, monthly heatmap, all metrics, trades table |
| `/learn`, `/settings` | Placeholder; theme and account |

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
