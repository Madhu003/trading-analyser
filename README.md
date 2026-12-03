# Trading Analyser — NIFTY 100 · 52-Week High Breakouts

Finds NIFTY 100 stocks trading at their 52-week high, tells you **how many shares to buy**, where the
**stop-loss (−30%)** and **target (+60%)** are, and backtests the same rules so you can judge whether
to believe them. Every number is configurable. Results are shown in the terminal and the web UI, and
everything is stored in a Supabase (Postgres) database.

```
trading-analyser/
├── dev.sh                 ← start backend + frontend in one go
├── deploy.sh              ← deploy: backend → Cloud Run, frontend → Firebase Hosting
├── firebase.json          ← Firebase Hosting config (.firebaserc: project + site)
├── backend/
│   ├── config.yaml        ← strategy settings (commented)
│   ├── .env.example       ← secrets & environment values: DATABASE_URL (Supabase), Upstox keys, FRONTEND_URL, …
│   ├── db/                ← old local SQLite file, kept only as a backup (gitignored)
│   ├── scripts/           ← migrate_sqlite.py: one-time copy of the old SQLite data into Supabase
│   ├── main.py            ← CommandLine: run / login / quote
│   ├── api.py             ← `uvicorn api:app` entry point (imports app.main)
│   ├── app/               ← HTTP layer — read top-down:
│   │   ├── main.py        ←   create_app(): FastAPI, CORS, error handling, routers
│   │   ├── handlers/      ←   routes only: system, runs, upstox, charts, orders, broker
│   │   ├── services/      ←   business logic per area (raise app.errors, never touch HTTP)
│   │   ├── models/        ←   Pydantic request / response schemas
│   │   ├── dependencies.py ←  FastAPI Depends(): settings, repositories, services
│   │   ├── errors.py      ←   NotFound / BadRequest / Unauthorized / … → HTTP status
│   │   └── config.py      ←   environment values (from .env)
│   ├── tests/             ← test_db.py, test_tool_portfolio.py, test_upstox_login.py (temporary Supabase schema)
│   └── screener/          ← domain core (also used by the CLI)
│       ├── constants.py   ← every fixed value: Upstox/NSE identifiers, statuses, reasons, limits
│       ├── settings.py    ← Settings.load() (config.yaml + .env + overrides), TokenStore
│       ├── db.py          ← Database: Supabase connection pool, schema
│       ├── repositories/  ← ALL SQL: runs, prices, universe, orders, tool positions, kv, stats
│       ├── universe.py    ← Stock, Universe (NIFTY 100 from NSE Indices → Upstox keys)
│       ├── upstox.py      ← UpstoxClient (login, candles, LTP, market status)
│       ├── data.py        ← MarketData, UpstoxPriceSource, SplitAdjuster
│       ├── strategy.py    ← BreakoutStrategy (weekly bars, 52W signal, today's scan), PositionSizer
│       ├── backtest.py    ← Backtester, Portfolio, Position
│       ├── analytics.py   ← TradeLedger, PerformanceAnalyzer, StatisticsReport, TrustEvaluator
│       ├── report.py      ← ConsoleReport, LedgerFormatter, ResultSerializer
│       ├── pipeline.py    ← ScreenerPipeline (universe → prices → scan → backtest → DB)
│       ├── orders.py      ← OrderService, OrderGuardrails, ConfirmationTokens, UpstoxOrderExecutor
│       ├── tool_portfolio.py ← ToolPortfolio: positions opened by the app, kept apart from your own shares
│       └── broker.py      ← Broker (order book, GTT, holdings, positions), Reconciler (tally)
└── frontend/              ← React + Vite UI
```

## Run it

```bash
./dev.sh          # first run installs everything; then open http://localhost:5173
```

Or run the CLI without the UI:

```bash
cd backend
.venv/bin/python main.py                          # config.yaml settings
.venv/bin/python main.py --sl 25 --target 50      # override for one run
.venv/bin/python main.py --symbols TCS INFY --start 2015-01-01
.venv/bin/python main.py --no-save                # don't save the run to the database
```

## Strategy rules

This is the 52-week-high system from LearnApp's *Basics of Trading* series (Prateek Singh & Tanmay Bhat),
traded weekly with Zerodha GTT orders. All of it is configurable in `config.yaml`, the CLI and the UI.

| Rule | Default | Setting |
|---|---|---|
| Universe | NIFTY 100 (live list from NSE Indices) | `SYMBOLS` to restrict |
| Timeframe | **Weekly** bars; scan Friday ~3 PM | `TIMEFRAME` (`weekly` / `daily`) |
| Buy | this week's High crosses the prior 52-week range → buy at Friday's close | `LOOKBACK_BARS`, `SIGNAL_PRICE`, `NEAR_HIGH_TOLERANCE_PCT` |
| Quantity | ₹5,000 per stock → qty = ⌊5000 ÷ price⌋ (stocks above ₹5,000 can't be bought) | `SIZING_MODE`, `CAPITAL_PER_STOCK`, `RISK_PER_TRADE_PCT` |
| StopLoss | max(entry − 30%, lowest Low of the last 10 weekly bars), raised every Friday, never lowered | `STOP_LOSS_PCT`, `TRAIL_BARS` |
| Target | entry + 60% → sell (GTT OCO) | `TARGET_PCT`, `TARGET_ACTION` (`exit` / `hold`) |
| Portfolio | ₹1,00,000, at most 20 stocks | `CAPITAL`, `MAX_OPEN_POSITIONS` |
| Costs | 0.1% per buy and per sell (0 to match a sheet without charges) | `COST_PER_SIDE_PCT` |

Exits are checked on **daily** prices (a GTT triggers on whatever day the price is touched), while new buys and
stop updates happen once a week, exactly as you'd run it by hand.

The UI has a left menu: **Dashboard**, **Buy candidates** (stocks whose 52-week high was hit today / on the last
trading day, with Initial SL / TSL / StopLoss / Target and a
candle chart, Buy + GTT), **Orders & positions**, **Backtest trades** (summary + full ledger in the tracking-sheet layout; click a trade to see
it on the chart), **Backtest report** (AmiBroker-style statistics, equity & drawdown, monthly returns) and
**Should I trust it?**, **Settings** and a **Glossary**. Every term has an ⓘ tooltip. Charts use TradingView
Lightweight Charts; icons are react-icons (Lucide).

**Frontend stack:** React + Vite, [shadcn/ui](https://ui.shadcn.com) components on Tailwind CSS v4 (dark mode by
default, toggle in the sidebar), TanStack Query for every API call (caching, auto-refresh of the order book, mutations
that refresh what they change) and TanStack Table v9 for sortable, paginated tables.

The backtest walks every stock on one shared calendar with one cash balance, so you can't
fund trades you couldn't afford. It's compared with equal-weight buy & hold of the same
stocks, and the **Should you trust it?** score checks sample size, profit factor, win rate
vs break-even, beating buy & hold, drawdown, and how much of the profit is still unrealized.

## Upstox

1. Create an app at <https://account.upstox.com/developer/apps> with redirect URL
   `http://localhost:8000/api/upstox/callback`.
2. `cp backend/.env.example backend/.env` and fill in `UPSTOX_API_KEY` / `UPSTOX_API_SECRET`.
3. Log in each morning (tokens expire at 3:30 AM IST): click **Connect Upstox** in the UI, or run
   `.venv/bin/python main.py login`.

The token comes from the Upstox login first. **Connect Upstox** sends you to Upstox's own login page.
- The redirect comes back with a one-time `state` value, valid for 10 minutes, so only a login started from this app
  is accepted.
- The token is saved in the database, and the app shows when it expires.
- **Disconnect** revokes the token at Upstox and deletes it.

If there's no token from the login, the backend uses `UPSTOX_ACCESS_TOKEN` from `backend/.env`. The app then shows
the token as coming from `.env`.

All market data comes from the Upstox SDK only: price history, the buy list's live prices (LTP), market status,
holdings and orders. Upstox candles aren't split-adjusted, so `SplitAdjuster` detects standard split/bonus ratios and
adjusts them (dividends aren't adjusted). The NIFTY 100 *membership list* comes from NSE Indices, because Upstox has no
index-constituents API; the instrument keys are built from its ISINs.

## Database (Supabase) — all app data

Every piece of data lives in your Supabase project (Postgres), in the private schema `trading`:

| Table | What |
|---|---|
| `prices`, `price_meta` | daily candles per source and symbol, refreshed once a day |
| `universe` | NIFTY 100 list from NSE Indices, refreshed weekly |
| `runs` + `signals`, `ledger`, `equity_curve`, `monthly_returns`, `yearly`, `exit_breakdown`, `per_symbol` | every screen + backtest run (last `keep_runs` kept); result rows are stored as JSON so every column comes back exactly |
| `orders` | every order sent to Upstox + its latest broker status |
| `tool_positions` | positions opened from the app (qty, fill, GTT, status, P&L), separate from shares you bought in Upstox |
| `kv` | today's Upstox login token |

Setup: put the connection string in `backend/.env` as `DATABASE_URL` (Supabase → **Connect** → URI;
percent-encode special characters in the password, e.g. `@` → `%40`). The tables are created on first start.

- The backend connects to Postgres directly (psycopg 3, with a connection pool). It never uses the Supabase Data API.
- The `trading` schema isn't exposed to the Data API, and every table has row-level security switched on with no
  policies. Only the backend can read the data, the Upstox token included.
- To browse the data, open the Supabase dashboard: **Table Editor**, then the `trading` schema.
- The UI reads the latest run back from the database, and **Settings → Run history** opens any earlier run.
- The tests create a temporary `test_…` schema and drop it afterwards.

Moving the old local data: `.venv/bin/python -m scripts.migrate_sqlite` copies `backend/db/trading.sqlite3` into
Supabase once. Add `--replace` to overwrite. The SQLite file isn't changed, so keep it as a backup.

## Sign-in (Firebase Authentication)

The web app opens on a sign-in page with a single **Continue with Google** button. Google is the only sign-in method:
the app has no e-mail/password form, and the backend refuses tokens from any other provider.

- **Backend check:** every API call carries the Firebase ID token. The backend verifies it against Google's public
  keys, the project (`FIREBASE_PROJECT_ID`) and the expiry. The sign-in provider must be `google.com`, and only
  emails listed in `AUTH_ALLOWED_EMAILS` get in, and if either setting is missing, every call is refused.
- **Public routes:** only `/api/health` and the Upstox redirect work without signing in.
- **Setup:**
  - `backend/.env`: `FIREBASE_PROJECT_ID` and `AUTH_ALLOWED_EMAILS`.
  - `frontend/.env.local`: the Firebase web config (`VITE_FIREBASE_*`, see `frontend/.env.example`).
  - Firebase console, **Authentication → Sign-in method**: enable Google. You can disable Email/Password.
- **Installed app:** sign-in uses a Google pop-up. Where pop-ups are blocked (some installed phone apps), it falls back
  to a full-page redirect.

## Install as an app (PWA)

The web app is a Progressive Web App, so it installs on desktop and phone and opens in its own window.

- **Desktop Chrome / Edge:** use the install icon in the address bar, or **Install app** in the sidebar.
- **Android Chrome:** use **Install app** in the sidebar, or the menu's **Add to Home screen**.
- **iPhone / iPad:** in Safari, tap **Share → Add to Home Screen**. The sidebar button shows these steps.

The service worker caches only the app shell (JS, CSS, fonts and icons), so the app opens fast. **API calls are
never cached**: prices, orders and holdings always come live from the backend. After a deploy, the open app shows
a "new version" toast with a **Reload** button. It never reloads on its own, so it can't interrupt an order.
The app is built with `vite-plugin-pwa`, and the icons are in `frontend/public/icons/`.

## Deploy (Firebase + Cloud Run)

`./deploy.sh` does both parts (or `./deploy.sh backend` / `./deploy.sh frontend` for one):

- **Backend → Cloud Run** (`trading-api`, Mumbai). It's built from `backend/Dockerfile` with `TZ=Asia/Kolkata`.
  - `DATABASE_URL` and the Upstox key and secret go to **Secret Manager**, read from `backend/.env`. They never go
    into the image or the repo.
  - The service runs a single instance, because Upstox login states and order-confirmation tokens are kept in
    memory.
- **Frontend → Firebase Hosting** (`upstox-trading-003-268eb.web.app`). The web app calls the Cloud Run URL
  directly, because Hosting's proxy cuts requests off after 60 s and a first scan of the day can take longer.
  - The script also adds the site to Firebase Auth's authorised domains.

Requirements:
- The Firebase project must be on the **Blaze** plan (Cloud Run needs billing).
- `gcloud` and `firebase` must be logged in.
- The redirect URL on your Upstox app must be `https://trading-api-<project-number>.asia-south1.run.app/api/upstox/callback`.
  The script prints the exact URL.
- `DATABASE_URL` must use Supabase's **session pooler** (IPv4), because Cloud Run can't reach the IPv6-only direct
  host.

## Orders (Upstox) — real orders, never automatic

**Buy + GTT** on the Buy candidates page and **Sell & clear GTT** on Orders & positions open a confirmation popup with
quantity, price, stop-loss, target, max loss, the exact steps, and every guardrail check. Nothing is sent until you tick
the acknowledgement, type the symbol and press Confirm. Every confirmed order is a **real order in your Upstox demat
account** (there is no paper mode). The server only places an order
with the one-time token from that preview (valid 2 minutes, single use).

- Buy = one Upstox **GTT MULTIPLE** order: ENTRY (buy now) + STOPLOSS + TARGET legs; whichever exit triggers first cancels the other.
- Sell = cancel that GTT, then market-sell the holding.
- Guardrails (server-side): NIFTY 100 only, order value ≤ `max_order_value`, stop < price < target, portfolio not full,
  not already held, no repeat within `duplicate_window_min`, live price within `price_tolerance_pct` of the plan,
  `max_orders_per_day`, market open, enough funds in the Upstox account. Limits can only be changed in `config.yaml`.
- **Tool portfolio:** every position the app opens is tracked on its own — quantity, buy fill, stop-loss/target GTT and
  status (PENDING → OPEN → EXITING → CLOSED, or CANCELLED), synced with Upstox every 30 s. If you also hold the same
  stock bought directly in Upstox, Holdings shows the split (**tool N / yours M**); the tool's buy limits count only its
  own positions, and **Sell** only ever sells the tool's shares.
- **Orders** shows today's Upstox order book (pending / executed / rejected / cancelled), GTTs and this tool's order log;
  **Holdings & positions** shows the demat holdings, today's positions and trades; **Upstox check** tests every API and
  reconciles the tool's log with the account (missing GTTs, quantity mismatches, rejected orders).

## Automating later

`main.py` exits non-zero on failure and saves every run to the database, so it can run from cron:

```cron
# 4:15 PM IST, weekdays, after the close — saves to Supabase
45 10 * * 1-5  cd /path/to/backend && .venv/bin/python main.py >> cron.log 2>&1
```

Cron only scans and backtests; it can't place orders (orders need the confirmation popup).

> Caveats: the backtest uses today's NIFTY 100 list, so stocks that dropped out of the index are missing
> (survivorship bias). Results are not investment advice. Start with small positions.
