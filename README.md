# Backtesting Engine

Test trading strategies on Indian stocks (NSE) using your own Zerodha Kite account for price data.
It runs on your own computer.

- **Look at any NSE stock, ETF or index:** price history from 1-minute to daily candles, and the
  latest price.
- **Build a strategy without code:** with a form, a visual editor, or a description in plain
  English (optional, needs an AI key or a local model).
- **Backtest it** with realistic brokerage, taxes and slippage, compared with the NIFTY 50.
- **Check you're not fooling yourself:** parameter search, walk-forward tests and a hidden
  holdout period.

The app only reads market data. It never places orders.

> For learning and research, not investment advice. Good past results don't mean a strategy will
> make money.

## What you need

- A Windows, Mac or Linux computer with about 10 GB of free disk space
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine with Compose)
- [Git](https://git-scm.com/downloads)
- A Zerodha account and your own Kite Connect app with its **paid "Connect" plan**. The free
  Personal plan gives the list of stocks but no prices, so charts and backtests won't work.

**Everyone uses their own Kite account.** After signing up you enter your own Kite keys. A Kite
account can be linked to one email only, and Zerodha issues keys for your use alone, so don't
share them.

## Set it up

### 1. Create your Kite app

1. Sign in at [developers.kite.trade](https://developers.kite.trade) and create an app on the
   paid Connect plan.
2. Set its **redirect URL** to exactly:

   ```
   http://localhost:3000/settings/kite
   ```

3. Keep the page open. You need its **API key** and **API secret** in step 5.

### 2. Download this project

Start Docker Desktop, open a terminal (PowerShell on Windows) and run:

```bash
git clone https://github.com/SnowAIQuant/backtest-engine.git
cd backtest-engine
cp .env.example .env
```

### 3. Fill in `.env`

Run this **twice** to get two random values:

```bash
docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_hex(32))"
```

Open the `.env` file in a text editor and change these lines:

| Line | Set it to |
|---|---|
| `JWT_SECRET=` | the first random value |
| `POSTGRES_PASSWORD=` | the second random value |
| `DATABASE_URL=` | replace `change-me` with that same second value |

`.env` holds your secrets. Git ignores it; never share or commit it.

### 4. Start it

```bash
docker compose up -d --build --wait
```

The first start takes several minutes.

### 5. Sign up and connect Kite

1. Open <http://localhost:3000/signup> and create your account.
2. Enter your Kite **API key** and **API secret**, then log in on Zerodha's page. The secret is
   stored encrypted and never shown again.
3. Open a stock, look at its chart, and click **Create a strategy**.

Prices download by themselves when you open a chart or run a backtest, and are saved for next
time. Zerodha ends logins around 6 AM, so you'll be asked to connect again each day. That's one
click and your Zerodha login; the keys are only needed once.

## Everyday commands

Run these in the project folder.

| To | Run |
|---|---|
| Start | `docker compose up -d` |
| Stop (keeps your data) | `docker compose down` |
| Apply changes to `.env` | `docker compose up -d` |
| Update to the latest version | `git pull`, then `docker compose up -d --build --wait` |
| Reset a forgotten password | `docker compose exec api python -m app.reset_password --email you@example.com` |
| See what went wrong | `docker compose logs --tail 100 api worker web` |

`docker compose down -v` also **deletes all accounts, strategies and saved prices**.

## Describing strategies in plain English (optional)

Set one of these in `.env`, then run `docker compose up -d`:

- **Claude:** put a key from [console.anthropic.com](https://console.anthropic.com) in
  `ANTHROPIC_API_KEY`. Usage is billed to you.
- **A model on your own computer:** set `AI_PROVIDER=local`; see [docs/ai.md](docs/ai.md).

Everything else works without it.

## Putting it online with Render (optional)

[`render.yaml`](render.yaml) describes the whole app for [Render](https://render.com): the
website, the API, the worker that runs backtests, Redis and a Postgres database with TimescaleDB.
In the Render Dashboard choose **New → Blueprint**, pick your copy of this repository and apply it.

- The worker, Redis and the database are on paid plans; Render's free plan has no workers, and its
  free databases are deleted after 30 days. The website is on the free plan, so it sleeps after
  15 minutes without visitors and takes about a minute to wake up.
- Render creates `JWT_SECRET` for you. Never change it: everyone's saved Kite keys become unreadable.
- Each person sets their Kite app's redirect URL to your site's address followed by `/settings/kite`.
- Anyone who finds the site can sign up, and they trust your server with their Kite API secret.

## If something goes wrong

| Problem | Fix |
|---|---|
| "Already linked to another email" | That Kite account is in use by another email on this copy. Sign in with that one, or remove Kite there in **Settings**. |
| Zerodha shows an error, or doesn't return to the app | Check the API key, and that the redirect URL matches step 1 exactly. |
| "Kite didn't accept the login" | The secret doesn't match the key. Choose **Use different Kite keys** and copy both again from the same Kite app. |
| "Your Kite Connect app doesn't include market data" | The app is on the free Personal plan. Use keys from a paid Connect app. |
| "port is already allocated" | Another program uses that port. For the database or Redis, change `POSTGRES_PORT` or `REDIS_PORT` in `.env`. |
| The app asks for your Kite keys again | `JWT_SECRET` was changed. It also protects the saved keys, so enter them again. |
| Database "password authentication failed" | `POSTGRES_PASSWORD` was changed after the first start. Put the old one back. |

Only run this on a computer and network you trust: other devices on the same network can reach it.
It isn't set up to be put on the internet.

## For developers

FastAPI, Celery and TimescaleDB in `backend/`; Next.js in `frontend/`. Start with
[CLAUDE.md](CLAUDE.md) for the rules the code follows, then:
[strategy format](docs/strategy-spec.md) · [engine](docs/engine.md) · [prices](docs/data.md) ·
[metrics](docs/metrics.md) · [optimisation](docs/optimisation.md) · [API](docs/api.md) ·
[frontend](docs/frontend.md)
